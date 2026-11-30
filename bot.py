import os
import json
import asyncio
from collections import deque

import httpx

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
LYNX_KEY = os.getenv("LYNX_API_KEY")

BASE = "https://api.lynxmetrics.com/v1/bacbo-live"
RESULTS_URL = BASE + "/results"
STREAM_URL = BASE + "/stream"

HISTORY_SIZE = 20

history = deque(maxlen=HISTORY_SIZE)
seen_ids = set()
sent_refs = set()
chat_ids = set()

last_id = None


if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN não configurado")

if not LYNX_KEY:
    raise RuntimeError("LYNX_API_KEY não configurado")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    chat_ids.add(update.effective_chat.id)

    await update.message.reply_text(
        "🐘 ELEPHANTBET BAC BO IA PRO\n\n"
        "Sistema automático iniciado!\n"
        "Monitorização Bac Bo Live ativa.\n\n"
        "Últimas 20 jogadas como base estatística."
    )


async def teste(update: Update, context: ContextTypes.DEFAULT_TYPE):

    try:
        async with httpx.AsyncClient(timeout=15) as client:

            response = await client.get(
                BASE + "/latest",
                headers={"x-api-key": LYNX_KEY}
            )

            response.raise_for_status()

            result = response.json().get("data")

        if result:
            await update.message.reply_text(
                "✅ API LIGADA\n\n"
                f"Último resultado: {result.get('outcome')}\n"
                f"ID: {result.get('id')}"
            )
        else:
            await update.message.reply_text(
                "Ainda não existem resultados disponíveis."
            )

    except Exception as error:

        print("ERRO TESTE:", repr(error))

        await update.message.reply_text(
            "❌ Falha na consulta da API."
        )


def add_round(result):

    global last_id

    if not result:
        return

    round_id = result.get("id")
    outcome = result.get("outcome")

    if not round_id or round_id in seen_ids:
        return

    if outcome not in ("player", "banker", "tie"):
        return

    history.append(outcome)
    seen_ids.add(round_id)
    last_id = round_id

    print(
        "NOVA RODADA:",
        round_id,
        outcome,
        "HISTÓRICO:",
        len(history)
    )


def calculate_signal():

    if len(history) < HISTORY_SIZE:
        return None

    player = history.count("player")
    banker = history.count("banker")

    if player > banker:
        return "🔵 PLAYER"

    if banker > player:
        return "🔴 BANKER"

    return None


async def send_signal(application, signal):

    for chat_id in list(chat_ids):

        try:
            await application.bot.send_message(
                chat_id=chat_id,
                text=signal
            )

        except Exception as error:

            print("ERRO TELEGRAM:", repr(error))


async def process_event(application, event, body):

    global last_id

    if event == "ready":

        for result in body.get("missed") or []:
            add_round(result)

        current = body.get("data")

        if current:
            add_round(current)

    elif event == "round":

        result = body.get("data")

        if result:
            add_round(result)

    elif event == "phase":

        if body.get("phase") != "betting":
            return

        ref = body.get("ref")

        if not ref or ref in sent_refs:
            return

        sent_refs.add(ref)

        signal = calculate_signal()

        if signal:
            print("INDICAÇÃO:", signal)

            await send_signal(application, signal)

        else:
            print("Sem indicação: histórico insuficiente ou empate estatístico.")

    elif event == "gap":

        print("AVISO: falha na sincronização do histórico.")


async def listen_lynx(application):

    global last_id

    timeout = httpx.Timeout(
        connect=15,
        read=None,
        write=15,
        pool=15
    )

    while True:

        try:

            async with httpx.AsyncClient(timeout=timeout) as client:

                # Carregar as últimas 20 jogadas

                response = await client.get(
                    RESULTS_URL,
                    params={"limit": HISTORY_SIZE},
                    headers={"x-api-key": LYNX_KEY}
                )

                response.raise_for_status()

                results = response.json().get("data", [])

                history.clear()
                seen_ids.clear()

                for result in reversed(results):
                    add_round(result)

                print(
                    "HISTÓRICO CARREGADO:",
                    len(history),
                    "jogadas"
                )

                headers = {
                    "x-api-key": LYNX_KEY,
                    "accept": "text/event-stream"
                }

                if last_id:
                    headers["last-event-id"] = last_id

                # Abrir fluxo em tempo real

                async with client.stream(
                    "GET",
                    STREAM_URL,
                    params={"phases": "1"},
                    headers=headers
                ) as response:

                    if response.status_code != 200:

                        await response.aread()

                        print(
                            "ERRO API:",
                            response.status_code,
                            response.text[:500]
                        )

                        await asyncio.sleep(10)
                        continue

                    event = None
                    data_lines = []

                    async for line in response.aiter_lines():

                        if line.startswith("event:"):

                            event = line[6:].strip()

                        elif line.startswith("data:"):

                            data_lines.append(
                                line[5:].strip()
                            )

                        elif line == "":

                            if event and data_lines:

                                body = json.loads(
                                    "\n".join(data_lines)
                                )

                                if event == "gap":
                                    last_id = None

                                await process_event(
                                    application,
                                    event,
                                    body
                                )

                            event = None
                            data_lines = []

        except Exception as error:

            print(
                "ERRO STREAM:",
                repr(error)
            )

        print("A tentar reconectar à LynxMetrics...")

        await asyncio.sleep(5)


async def post_init(application):

    application.create_task(
        listen_lynx(application)
    )


def main():

    app = (
        Application.builder()
        .token(TOKEN)
        .post_init(post_init)
        .build()
    )

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        CommandHandler("teste", teste)
    )

    print(
        "ELEPHANTBET BAC BO IA PRO INICIADO!"
    )

    app.run_polling()


if __name__ == "__main__":
    main()

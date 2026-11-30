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


# =====================================
# CONFIGURAÇÕES
# =====================================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
LYNX_KEY = os.getenv("LYNX_API_KEY")

BASE = "https://api.lynxmetrics.com/v1/bacbo-live"

RESULTS_URL = BASE + "/results"
STREAM_URL = BASE + "/stream"

HISTORY_SIZE = 20

# Guardar apenas PLAYER e BANKER
history = deque(maxlen=HISTORY_SIZE)

seen_ids = set()
sent_refs = set()
chat_ids = set()

last_id = None


if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN não configurado")

if not LYNX_KEY:
    raise RuntimeError("LYNX_API_KEY não configurado")


# =====================================
# TELEGRAM / START
# =====================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    chat_ids.add(update.effective_chat.id)

    await update.message.reply_text(
        "🐘 ELEPHANTBET BAC BO IA PRO\n\n"
        "✅ Sistema automático iniciado!\n"
        "📡 Monitorização Bac Bo Live ativa.\n\n"
        "Aguardando atualizações..."
    )


# =====================================
# TESTE DA API
# =====================================

async def teste(update: Update, context: ContextTypes.DEFAULT_TYPE):

    try:

        async with httpx.AsyncClient(timeout=20) as client:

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
                "Ainda não existem resultados."
            )

    except Exception as error:

        print("ERRO TESTE:", repr(error))

        await update.message.reply_text(
            "❌ Falha na ligação à API."
        )


# =====================================
# REGISTAR RESULTADOS
# =====================================

def add_round(result):

    global last_id

    if not result:
        return

    round_id = result.get("id")
    outcome = result.get("outcome")

    if not round_id:
        return

    if round_id in seen_ids:
        return

    if outcome not in ("player", "banker", "tie"):
        return

    seen_ids.add(round_id)

    last_id = round_id

    # Excluir empates do histórico
    if outcome in ("player", "banker"):

        history.append(outcome)

    print(
        "NOVA RODADA:",
        outcome,
        "| Histórico decisivo:",
        len(history)
    )


# =====================================
# CARREGAR ÚLTIMOS RESULTADOS
# =====================================

async def load_history(client):

    global last_id

    response = await client.get(
        RESULTS_URL,
        params={"limit": 250},
        headers={"x-api-key": LYNX_KEY}
    )

    response.raise_for_status()

    results = response.json().get("data", [])

    history.clear()
    seen_ids.clear()

    last_id = None

    # API entrega do mais recente para o mais antigo.
    # Inverter para construir o histórico corretamente.

    for result in reversed(results):

        add_round(result)

    print(
        "HISTÓRICO INICIALIZADO:",
        len(history),
        "resultados decisivos"
    )


# =====================================
# RECUPERAR RESULTADOS PERDIDOS
# =====================================

async def recover_history(client):

    global last_id

    if not last_id:
        await load_history(client)
        return

    response = await client.get(
        RESULTS_URL,
        params={
            "after": last_id,
            "limit": 250
        },
        headers={"x-api-key": LYNX_KEY}
    )

    response.raise_for_status()

    results = response.json().get("data", [])

    for result in results:

        add_round(result)

    print("SINCRONIZAÇÃO CONCLUÍDA.")


# =====================================
# CALCULAR INDICAÇÃO
# =====================================

def calculate_signal():

    if len(history) < HISTORY_SIZE:

        print("Aguardando 20 resultados decisivos.")

        return None

    player = history.count("player")
    banker = history.count("banker")

    print(
        "ANÁLISE:",
        "PLAYER =", player,
        "| BANKER =", banker
    )

    if player > banker:

        return "🔵 PLAYER"

    if banker > player:

        return "🔴 BANKER"

    return None


# =====================================
# ENVIAR INDICAÇÃO
# =====================================

async def send_signal(application, signal):

    for chat_id in list(chat_ids):

        try:

            await application.bot.send_message(
                chat_id=chat_id,
                text=signal
            )

            print("INDICAÇÃO ENVIADA:", signal)

        except Exception as error:

            print("ERRO TELEGRAM:", repr(error))


# =====================================
# PROCESSAR EVENTOS DA API
# =====================================

async def process_event(application, event, body):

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

        phase = body.get("phase")

        if phase != "betting":
            return

        ref = body.get("ref")

        if not ref or ref in sent_refs:
            return

        sent_refs.add(ref)

        signal = calculate_signal()

        if signal:

            await send_signal(
                application,
                signal
            )

        else:

            print(
                "SEM INDICAÇÃO: histórico insuficiente "
                "ou contagem empatada."
            )

    elif event == "gap":

        print("AVISO: falha de sincronização.")

    elif event == "closed":

        print("STREAM FECHADO POR OUTRA CONEXÃO.")


# =====================================
# MONITORIZAÇÃO AUTOMÁTICA
# =====================================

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

            async with httpx.AsyncClient(
                timeout=timeout
            ) as client:

                # Carregar histórico inicial

                if not history:

                    await load_history(client)

                headers = {
                    "x-api-key": LYNX_KEY,
                    "accept": "text/event-stream"
                }

                if last_id:

                    headers["last-event-id"] = last_id

                print("A ABRIR STREAM LYNXMETRICS...")

                async with client.stream(
                    "GET",
                    STREAM_URL,
                    params={
                        "phases": "1"
                    },
                    headers=headers
                ) as response:

                    if response.status_code != 200:

                        error_text = (
                            await response.aread()
                        ).decode("utf-8", errors="replace")

                        print(
                            "ERRO API:",
                            response.status_code,
                            error_text[:500]
                        )

                        await asyncio.sleep(10)

                        continue

                    print("STREAM CONECTADO COM SUCESSO!")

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

                                    await recover_history(client)

                                elif event == "closed":

                                    print(
                                        "Outra conexão substituiu este stream."
                                    )

                                    return

                                else:

                                    await process_event(
                                        application,
                                        event,
                                        body
                                    )

                                # Atualizar último ID recebido
                                if event == "round":

                                    result = body.get("data")

                                    if result:

                                        last_id = result.get("id")

                            event = None
                            data_lines = []

        except Exception as error:

            print(
                "ERRO STREAM:",
                repr(error)
            )

        print(
            "A tentar reconectar à LynxMetrics..."
        )

        await asyncio.sleep(5)


# =====================================
# INICIALIZAÇÃO
# =====================================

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
        "🐘 ELEPHANTBET BAC BO IA PRO INICIADO!"
    )

    app.run_polling()


if __name__ == "__main__":

    main()

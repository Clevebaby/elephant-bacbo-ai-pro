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

history = deque(maxlen=HISTORY_SIZE)

seen_ids = set()
sent_refs = set()
chat_ids = set()

last_id = None
history_loaded = False


if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN não configurado")

if not LYNX_KEY:
    raise RuntimeError("LYNX_API_KEY não configurado")


# =====================================
# START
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
                f"Resultado: {result.get('outcome')}\n"
                f"ID: {result.get('id')}"
            )

        else:

            await update.message.reply_text(
                "Não existem resultados disponíveis."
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

    if not isinstance(result, dict):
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

    # Empates não entram no histórico

    if outcome in ("player", "banker"):

        history.append(outcome)

    print(
        "NOVA RODADA:",
        outcome,
        "| Histórico decisivo:",
        len(history)
    )


# =====================================
# CARREGAR HISTÓRICO INICIAL
# =====================================

async def load_history(client):

    global last_id
    global history_loaded

    response = await client.get(
        RESULTS_URL,
        params={"limit": 250},
        headers={"x-api-key": LYNX_KEY}
    )

    response.raise_for_status()

    results = response.json().get("data", [])

    if not isinstance(results, list):
        raise ValueError("Formato inesperado no histórico da API.")

    history.clear()
    seen_ids.clear()

    last_id = None

    # A API entrega do mais recente para o mais antigo.
    # Inverter para manter a ordem cronológica.

    for result in reversed(results):

        add_round(result)

    history_loaded = True

    print(
        "HISTÓRICO CARREGADO:",
        len(history),
        "resultados decisivos"
    )


# =====================================
# RECUPERAR RODADAS PERDIDAS
# =====================================

async def recover_history(client):

    global last_id

    if not last_id:

        await load_history(client)
        return

    cursor = last_id

    response = await client.get(
        RESULTS_URL,
        params={
            "after": cursor,
            "limit": 250
        },
        headers={"x-api-key": LYNX_KEY}
    )

    response.raise_for_status()

    results = response.json().get("data", [])

    for result in results:

        add_round(result)

    print("RECUPERAÇÃO CONCLUÍDA.")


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
# PROCESSAR EVENTOS
# =====================================

async def process_event(application, event, body):

    if event == "ready":

        if body.get("resyncError"):

            print(
                "AVISO DE RECUPERAÇÃO:",
                body.get("resyncError")
            )

            await recover_history_from_start(application)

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

        if phase != "resolving":
            return

        ref = body.get("roundId")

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
                "ou contagem igual."
            )

    elif event == "gap":

        print("AVISO: falha de sincronização.")

    elif event == "closed":

        print("STREAM ENCERRADO. A preparar reconexão.")


# =====================================
# RECUPERAÇÃO COMPLETA
# =====================================

async def recover_history_from_start(application):

    global last_id

    timeout = httpx.Timeout(20)

    async with httpx.AsyncClient(timeout=timeout) as client:

        await load_history(client)


# =====================================
# MONITORIZAÇÃO AUTOMÁTICA
# =====================================

async def listen_lynx(application):

    global last_id
    global history_loaded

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

                if not history_loaded:

                    await load_history(client)

                headers = {
                    "x-api-key": LYNX_KEY,
                    "accept": "text/event-stream"
                }

                # Recuperar a partir da última rodada recebida

                if last_id:

                    headers["last-event-id"] = last_id

                print("A ABRIR STREAM LYNXMETRICS...")

                async with client.stream(
                    "GET",
                    STREAM_URL,
                    params={"phases": "1"},
                    headers=headers
                ) as response:

                    response.raise_for_status()

                    print("STREAM CONECTADO!")

                    event = None
                    data_lines = []
                    reconnect = False

                    async for line in response.aiter_lines():

                        if line.startswith("event:"):

                            event = line.split(":", 1)[1].strip()

                        elif line.startswith("data:"):

                            value = line.split(":", 1)[1]

                            data_lines.append(value.lstrip())

                        elif line == "":

                            if event and data_lines:

                                try:

                                    body = json.loads(
                                        "\n".join(data_lines)
                                    )

                                    await process_event(
                                        application,
                                        event,
                                        body
                                    )

                                except Exception as error:

                                    print(
                                        "ERRO AO PROCESSAR EVENTO:",
                                        repr(error)
                                    )

                                if event == "closed":

                                    reconnect = True
                                    break

                            event = None
                            data_lines = []

                    if not reconnect:

                        print("STREAM TERMINOU.")

        except Exception as error:

            print(
                "ERRO STREAM:",
                repr(error)
            )

        print("A RECONECTAR À LYNXMETRICS...")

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

    print("🐘 ELEPHANTBET BAC BO IA PRO INICIADO!")

    app.run_polling()


if __name__ == "__main__":

    main()

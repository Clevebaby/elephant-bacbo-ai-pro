import os
import json
import asyncio
import logging

from collections import deque
from pathlib import Path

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

TABLE_ID = "BacBo00000000001"

HISTORY_SIZE = 20

DATA_FILE = Path("elephant_data.json")

history = deque(maxlen=HISTORY_SIZE)

chat_ids = set()
seen_ids = set()
sent_refs = set()

pending_signals = {}

stats = {
    "total": 0,
    "wins": 0,
    "losses": 0
}

last_id = None
history_loaded = False

logging.basicConfig(level=logging.INFO)

logger = logging.getLogger("ELEPHANTBET")


if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN não configurado")

if not LYNX_KEY:
    raise RuntimeError("LYNX_API_KEY não configurado")


# =====================================
# ARMAZENAMENTO
# =====================================

def save_data():

    data = {
        "chat_ids": list(chat_ids),
        "stats": stats,
        "pending_signals": pending_signals
    }

    DATA_FILE.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8"
    )


def load_data():

    global chat_ids
    global stats
    global pending_signals

    if not DATA_FILE.exists():
        return

    try:

        data = json.loads(
            DATA_FILE.read_text(encoding="utf-8")
        )

        chat_ids = set(data.get("chat_ids", []))

        stats.update(data.get("stats", {}))

        pending_signals = data.get(
            "pending_signals", {}
        )

    except Exception as error:

        logger.error("ERRO AO CARREGAR DADOS: %s", error)


# =====================================
# FILTRAR MESA
# =====================================

def valid_table(result):

    if not isinstance(result, dict):
        return False

    return result.get("tableId") == TABLE_ID


# =====================================
# INICIAR
# =====================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    chat_ids.add(update.effective_chat.id)

    save_data()

    await update.message.reply_text(
        "🐘 ELEPHANTBET BAC BO IA PRO V2.0\n\n"
        "✅ Sistema automático ativado!\n"
        "📡 Mesa 1 monitorizada.\n"
        "📊 Análise estatística ativada.\n\n"
        "Comandos:\n"
        "/status - Estado do sistema\n"
        "/teste - Testar API\n"
        "/stats - Estatísticas"
    )


# =====================================
# TESTAR API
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

        if result and valid_table(result):

            await update.message.reply_text(
                "✅ API LIGADA\n\n"
                f"Mesa: {result.get('tableId')}\n"
                f"Resultado: {result.get('outcome')}\n"
                f"ID: {result.get('id')}"
            )

        else:

            await update.message.reply_text(
                "API respondeu, mas não confirmou a mesa 1."
            )

    except Exception as error:

        logger.error("TESTE API: %s", error)

        await update.message.reply_text(
            "❌ Falha na ligação à API."
        )


# =====================================
# ESTADO
# =====================================

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(
        "🐘 ELEPHANTBET BAC BO IA PRO\n\n"
        f"📡 Histórico: {len(history)}/20\n"
        f"📊 Sinais: {stats['total']}\n"
        f"✅ Acertos: {stats['wins']}\n"
        f"❌ Erros: {stats['losses']}\n"
        f"👥 Utilizadores: {len(chat_ids)}"
    )


# =====================================
# ESTATÍSTICAS
# =====================================

async def statistics(update: Update, context: ContextTypes.DEFAULT_TYPE):

    total = stats["wins"] + stats["losses"]

    accuracy = (
        stats["wins"] / total * 100
        if total else 0
    )

    await update.message.reply_text(
        "📊 ESTATÍSTICAS BAC BO\n\n"
        f"Sinais avaliados: {total}\n"
        f"Acertos: {stats['wins']}\n"
        f"Erros: {stats['losses']}\n"
        f"Taxa de acerto: {accuracy:.1f}%"
    )


# =====================================
# REGISTAR RESULTADO
# =====================================

def add_round(result):

    global last_id

    if not valid_table(result):
        return

    round_id = result.get("id")
    outcome = result.get("outcome")

    if not round_id or round_id in seen_ids:
        return

    if outcome not in ("player", "banker", "tie"):
        return

    seen_ids.add(round_id)

    last_id = round_id

    if outcome in ("player", "banker"):

        history.append(outcome)

    logger.info(
        "NOVA RONDA: %s | HISTÓRICO: %s",
        outcome,
        len(history)
    )


# =====================================
# CARREGAR HISTÓRICO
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
        raise ValueError("Histórico inválido.")

    history.clear()
    seen_ids.clear()

    last_id = None

    for result in reversed(results):

        add_round(result)

    history_loaded = True

    logger.info(
        "HISTÓRICO CARREGADO: %s",
        len(history)
    )


# =====================================
# ANÁLISE ESTATÍSTICA
# =====================================

def calculate_signal():

    if len(history) < HISTORY_SIZE:
        return None

    player = history.count("player")
    banker = history.count("banker")

    difference = abs(player - banker)

    # Exigir diferença mínima de 4 resultados.
    # Isto é um filtro estatístico, não uma garantia.

    if difference < 4:
        return None

    if player > banker:
        return "player"

    return "banker"


# =====================================
# ENVIAR SINAL
# =====================================

async def send_signal(application, signal, ref):

    message = (
        "🐘 ELEPHANTBET BAC BO IA PRO V2.0\n\n"
        "🎯 NOVA INDICAÇÃO ESTATÍSTICA\n\n"
        f"Direção: {'🔵 PLAYER' if signal == 'player' else '🔴 BANKER'}\n\n"
        f"📊 PLAYER: {history.count('player')}\n"
        f"📊 BANKER: {history.count('banker')}\n\n"
        f"📋 Ronda: {ref}\n"
        "⚠️ Análise estatística, sem garantia de resultado."
    )

    for chat_id in list(chat_ids):

        try:

            await application.bot.send_message(
                chat_id=chat_id,
                text=message
            )

        except Exception as error:

            logger.error(
                "ERRO TELEGRAM: %s",
                error
            )


# =====================================
# PROCESSAR EVENTOS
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

            ref = result.get("ref")

            if ref and ref in pending_signals:

                signal = pending_signals.pop(ref)

                stats["total"] += 1

                if signal == result.get("outcome"):
                    stats["wins"] += 1
                else:
                    stats["losses"] += 1

                save_data()

    elif event == "phase":

        phase = body.get("phase")

        ref = body.get("ref") or body.get("roundId")

        if phase != "betting":
            return

        if not ref or ref in sent_refs:
            return

        sent_refs.add(ref)

        signal = calculate_signal()

        if signal:

            pending_signals[ref] = signal

            save_data()

            await send_signal(
                application,
                signal,
                ref
            )

            logger.info("SINAL ENVIADO: %s", signal)

        else:

            logger.info("SEM SINAL: análise insuficiente.")

    elif event == "gap":

        logger.warning("FALHA DE SINCRONIZAÇÃO.")

    elif event == "closed":

        logger.warning("STREAM ENCERRADO.")


# =====================================
# MONITORIZAÇÃO AUTOMÁTICA
# =====================================

async def
listen_lynx(application):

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

                if last_id:
                    headers["last-event-id"] = last_id

                logger.info("A ABRIR STREAM...")

                async with client.stream(
                    "GET",
                    STREAM_URL,
                    params={"phases": "1"},
                    headers=headers
                ) as response:

                    response.raise_for_status()

                    logger.info("STREAM CONECTADO!")

                    event = None
                    data_lines = []

                    async for line in response.aiter_lines():

                        if line.startswith("event:"):
                            event = line.split(":", 1)[1].strip()

                        elif line.startswith("data:"):
                            data_lines.append(
                                line.split(":", 1)[1].lstrip()
                            )

                        elif line == "":

                            if event and data_lines:

                                body = json.loads(
                                    "\n".join(data_lines)
                                )

                                await process_event(
                                    application,
                                    event,
                                    body
                                )

                            event = None
                            data_lines = []

        except Exception as error:

            logger.exception("ERRO STREAM: %s", error)

        logger.info("A RECONECTAR EM 5 SEGUNDOS...")

        await asyncio.sleep(5)


# =====================================
# INICIALIZAÇÃO
# =====================================

async def post_init(application):

    load_data()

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

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("teste", teste))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("stats", statistics))

    logger.info("🐘 ELEPHANTBET BAC BO IA PRO V2.0 INICIADO!")

    app.run_polling()


if __name__ == "__main__":
    main()

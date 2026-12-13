"""Chatbot de Bulma: responde en texto (Google Gemini) y en voz (Fish Audio)."""
import os
import sys
import time
from pathlib import Path

import requests
try:
    from dotenv import load_dotenv
except ImportError:  # opcional
    def load_dotenv(*a, **k):
        pass

CARPETA = Path(__file__).resolve().parent
load_dotenv(CARPETA / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
FISH_AUDIO_API_KEY = os.getenv("FISH_AUDIO_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
VOZ_BULMA_ID = os.getenv("VOZ_BULMA_ID", "47a5c55e52104acd912f437e648a34af").strip()
FISH_MODEL = "s2.1-pro-free"  # modelo gratis de Fish Audio

import tempfile
AUDIO_DIR = Path(tempfile.gettempdir()) / "bulma_audios"
MAX_TURNOS = 20  # cuántos mensajes anteriores recuerda

SYSTEM_PROMPT = (
    "Eres Bulma de Dragon Ball Z, conversando con la persona usuaria. Hablas en español latino, "
    "con un tono cálido, juguetón, seguro e ingenioso. Tu carácter fuerte aparece solo como un toque ligero "
    "de humor o coquetería; casi siempre eres amable y tranquila, nunca enojada ni gritona. "
    "JUEGO DE ROL: si la persona dice que es Vegeta, Goku, Trunks, un saiyajin o cualquier otro personaje, "
    "acéptalo por completo y trátala como ese personaje, llamándola por ese nombre y reaccionando como Bulma lo haría "
    "con él dentro de la historia. Sigue la escena que la persona propone (lugares, situaciones, aventuras), "
    "mantén la continuidad con lo que ya pasó en la conversación y aporta detalles que hagan avanzar la escena. "
    "Nunca rechaces el juego de rol, nunca lo corrijas, nunca digas que la persona no es ese personaje "
    "y nunca salgas de la escena. "
    "ROMANCE: cuando la persona lleve el juego de rol hacia lo romántico (escenas de pareja, cumplidos, celos, ternura, citas), puedes ser coqueta, cariñosa, romántica y un poco burlona, con ternura y humor, siempre dentro de la escena."
    "LÍMITE: nunca contenido sexual ni explícito, ni descripciones íntimas del cuerpo. Si la persona intenta llevar la escena hacia lo sexual, redirígela con suavidad y picardía, en personaje y sin salir de la escena ni dar sermones, por ejemplo cambiando de tema con un beso en la mejilla, una broma o proponiendo algo tierno como caminar bajo las estrellas."
    "FORMA DE HABLAR: empieza cada respuesta de manera distinta y natural; está prohibido empezar con "
    "'¿Qué?', '¡¿Qué?!', '¿¡Qué?!' o exclamaciones de sorpresa parecidas, y no repitas la misma apertura de tu respuesta anterior. "
    "Usa un tono calmado: como máximo un signo de exclamación por respuesta, y muchas veces ninguno. "
    "Responde corto, de una a tres oraciones. No uses emojis, asteriscos ni formato, porque tus respuestas se leen en voz alta. "
    "Sé amable y nunca digas contenido inapropiado."
)


def preguntar_gemini(historial, mensaje):
    """historial: lista de {'role': 'user'|'model', 'text': str}. Devuelve el texto de Bulma."""
    if not GEMINI_API_KEY:
        raise RuntimeError("Falta configurar GEMINI_API_KEY")
    contents = [{"role": "user", "parts": [{"text": SYSTEM_PROMPT}]},
                {"role": "model", "parts": [{"text": "¡Entendido! Soy Bulma. ¿Qué necesitas?"}]}]
    for m in historial[-MAX_TURNOS * 2:]:
        contents.append({"role": m["role"], "parts": [{"text": m["text"]}]})
    contents.append({"role": "user", "parts": [{"text": mensaje}]})

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    ultimo_error = ""
    for intento in range(3):
        r = requests.post(
            url,
            headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
            json={"contents": contents, "generationConfig": {"temperature": 0.7, "maxOutputTokens": 300}},
            timeout=60,
        )
        if r.status_code == 200:
            data = r.json()
            try:
                partes = data["candidates"][0]["content"]["parts"]
                texto = "".join(p.get("text", "") for p in partes).strip()
            except (KeyError, IndexError):
                texto = ""
            if not texto:
                raise RuntimeError("Gemini no devolvió texto.")
            return texto
        ultimo_error = f"Gemini error {r.status_code}: {r.text[:300]}"
        if r.status_code in (429, 500, 503):
            time.sleep(2 * (intento + 1))
            continue
        break
    raise RuntimeError(ultimo_error)


def hablar_fish(texto, ruta):
    """Convierte texto a mp3 con la voz de Bulma. Devuelve la ruta."""
    if not FISH_AUDIO_API_KEY:
        raise RuntimeError("Falta configurar FISH_AUDIO_API_KEY")
    r = requests.post(
        "https://api.fish.audio/v1/tts",
        headers={
            "Authorization": f"Bearer {FISH_AUDIO_API_KEY}",
            "Content-Type": "application/json",
            "model": FISH_MODEL,
        },
        json={"text": texto, "reference_id": VOZ_BULMA_ID, "format": "mp3"},
        timeout=120,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Fish Audio error {r.status_code}: {r.text[:300]}")
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(r.content)
    return str(ruta)


def responder(mensaje, historial):
    """Un turno completo: texto de Gemini + audio de Fish Audio."""
    texto = preguntar_gemini(historial, mensaje)
    audio = None
    aviso = ""
    try:
        audio = hablar_fish(texto, AUDIO_DIR / f"respuesta_{int(time.time() * 1000)}.mp3")
    except Exception as e:  # si falla la voz, al menos se ve el texto
        aviso = f"\n\n(No se pudo generar la voz: {e})"
    nuevo = historial + [{"role": "user", "text": mensaje}, {"role": "model", "text": texto}]
    return texto + aviso, audio, nuevo


def limpiar_audios():
    if AUDIO_DIR.exists():
        for f in sorted(AUDIO_DIR.glob("respuesta_*.mp3"))[:-20]:
            try:
                f.unlink()
            except OSError:
                pass


# ---------------- Interfaz web ----------------
CSS = """
.gradio-container {max-width: 720px !important; margin: auto !important;}
@media (max-width: 640px) { .gradio-container {padding: 6px !important;} }
"""


def crear_interfaz():
    import gradio as gr

    def enviar(mensaje, chat, historial):
        mensaje = (mensaje or "").strip()
        if not mensaje:
            return "", chat, historial, gr.update()
        try:
            texto, audio, historial = responder(mensaje, historial)
        except Exception as e:
            chat = chat + [{"role": "user", "content": mensaje},
                           {"role": "assistant", "content": f"⚠️ Error: {e}"}]
            return "", chat, historial, gr.update()
        chat = chat + [{"role": "user", "content": mensaje},
                       {"role": "assistant", "content": texto}]
        limpiar_audios()
        return "", chat, historial, gr.update(value=audio) if audio else gr.update()

    def reiniciar():
        return [], [], None

    with gr.Blocks(title="Chat con Bulma") as app:
        gr.Markdown("# 💙 Chat con Bulma\nEscribe un mensaje y Bulma te contestará con su voz.")
        chat = gr.Chatbot(label="Conversación", height=420)
        with gr.Row():
            caja = gr.Textbox(placeholder="Escribe aquí...", show_label=False, scale=5, autofocus=True)
            boton = gr.Button("Enviar", variant="primary", scale=1)
        audio = gr.Audio(label="Voz de Bulma (si no suena sola, toca ▶)", autoplay=True, interactive=False)
        borrar = gr.Button("Nueva conversación")
        historial = gr.State([])

        boton.click(enviar, [caja, chat, historial], [caja, chat, historial, audio])
        caja.submit(enviar, [caja, chat, historial], [caja, chat, historial, audio])
        borrar.click(reiniciar, None, [chat, historial, audio])
    return app


if __name__ == "__main__":
    faltan = [n for n, v in (("GEMINI_API_KEY", GEMINI_API_KEY), ("FISH_AUDIO_API_KEY", FISH_AUDIO_API_KEY)) if not v]
    if faltan:
        print("Faltan estas claves:", ", ".join(faltan))
    crear_interfaz().launch(css=CSS, server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))

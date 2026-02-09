import json
import os
import queue
import re
import subprocess
import time
import webbrowser

import pyttsx3
import sounddevice as sd
from vosk import KaldiRecognizer, Model

MODEL_PATH = os.environ.get("VOSK_MODEL_PATH", "models/vosk-model-small-en-us-0.15")
DEFAULT_BROWSER = os.environ.get("CHATBOT_BROWSER", "")
REQUIRE_CONFIRM = os.environ.get("CHATBOT_CONFIRM", "1") == "1"

URL_RE = re.compile(r"https?://\S+")


def speak(engine, text):
	print(f"Assistant: {text}")
	engine.say(text)
	engine.runAndWait()


def pick_browser():
	if not DEFAULT_BROWSER:
		return None
	try:
		return webbrowser.get(DEFAULT_BROWSER)
	except webbrowser.Error:
		return None


def open_url(url):
	browser = pick_browser()
	if browser:
		browser.open(url)
	else:
		webbrowser.open(url)


def open_app(app_name):
	# Try to launch a GUI app by name (Ubuntu). This relies on the app being in PATH.
	subprocess.Popen([app_name])


def run_command(cmd):
	return subprocess.run(cmd, shell=True, check=False)


def confirm(prompt):
	if not REQUIRE_CONFIRM:
		return True
	answer = input(f"{prompt} (y/N): ").strip().lower()
	return answer in {"y", "yes"}


def classify(text):
	text = text.strip()
	lower = text.lower()

	if lower in {"exit", "quit", "bye"}:
		return ("exit", "")

	url_match = URL_RE.search(text)
	if url_match:
		return ("open_url", url_match.group(0))

	if lower.startswith("open "):
		return ("open_app", text[5:].strip())

	if lower.startswith("search "):
		return ("search", text[7:].strip())

	if lower.startswith("run "):
		return ("run", text[4:].strip())

	return ("unknown", text)


def listen_once(recognizer, sample_rate, timeout_s=10):
	audio_queue = queue.Queue()

	def callback(indata, frames, time_info, status):
		_ = frames
		_ = time_info
		if status:
			print(status)
		audio_queue.put(bytes(indata))

	start = time.time()
	text = ""
	with sd.RawInputStream(
		samplerate=sample_rate,
		blocksize=8000,
		dtype="int16",
		channels=1,
		callback=callback,
	):
		while time.time() - start < timeout_s:
			data = audio_queue.get()
			if recognizer.AcceptWaveform(data):
				result = json.loads(recognizer.Result())
				text = result.get("text", "")
				if text:
					break
		if not text:
			result = json.loads(recognizer.FinalResult())
			text = result.get("text", "")

	return text.strip()


def main():
	engine = pyttsx3.init()

	if not os.path.isdir(MODEL_PATH):
		speak(
			engine,
			"Vosk model not found. Set VOSK_MODEL_PATH or put the model under models/.",
		)
		return

	model = Model(MODEL_PATH)
	device_info = sd.query_devices(None, "input")
	sample_rate = int(device_info["default_samplerate"])
	recognizer = KaldiRecognizer(model, sample_rate)

	speak(
		engine,
		"Ready. Say a command like: open https://www.youtube.com, open firefox, search cats, or run ls.",
	)

	while True:
		try:
			print("Listening... (or type a command)")
			spoken = listen_once(recognizer, sample_rate)
			text = spoken or input("You: ").strip()
		except KeyboardInterrupt:
			break

		if not text:
			speak(engine, "I did not catch that.")
			continue

		action, payload = classify(text)

		if action == "exit":
			speak(engine, "Goodbye.")
			break

		if action == "open_url":
			speak(engine, f"Opening {payload}.")
			open_url(payload)
			continue

		if action == "search":
			url = f"https://www.google.com/search?q={payload.replace(' ', '+')}"
			speak(engine, f"Searching for {payload}.")
			open_url(url)
			continue

		if action == "open_app":
			if not payload:
				speak(engine, "Tell me which app to open.")
				continue
			speak(engine, f"Opening {payload}.")
			try:
				open_app(payload)
			except FileNotFoundError:
				speak(engine, "I could not find that app in PATH.")
			continue

		if action == "run":
			if not payload:
				speak(engine, "Tell me which command to run.")
				continue
			if not confirm(f"Run command: {payload}"):
				speak(engine, "Canceled.")
				continue
			result = run_command(payload)
			speak(engine, f"Command finished with exit code {result.returncode}.")
			continue

		speak(engine, "Sorry, I do not know that command.")


if __name__ == "__main__":
	main()
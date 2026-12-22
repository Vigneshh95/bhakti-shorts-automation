"""Runs ON KAGGLE (free GPU), pushed there by shorts/stages/tts_indicf5.py.

Speaks each line in the voice of a reference recording with IndicF5 (AI4Bharat, MIT licence;
Tamil and 10 other Indian languages), then finds when each word is spoken with a forced
aligner (torchaudio's MMS model, via romanised text), for the word-by-word captions.

Inputs (embedded below by tts_indicf5.py): the reference recording (FLAC) and its exact words,
and the lines to speak. IndicF5 is gated on Hugging Face: the notebook reads a Kaggle secret
HF_TOKEN (Add-ons > Secrets in the notebook editor), so no token is ever in this code.
Output in /kaggle/working: voice.zip (line_01.wav + line_01.json …) and run_log.txt."""
import base64
import json
import os
import subprocess
import sys
import time
import zipfile

INPUTS = {}  # filled in by tts_indicf5.py: {"ref.flac": "<base64>", "ref_text": "...", "lines": ["...", ...]}

T0 = time.time()
OUT = "/kaggle/working"
LOG = open(os.path.join(OUT, "run_log.txt"), "w")


def log(*parts):
    line = f"[{time.time() - T0:6.1f}s] " + " ".join(str(p) for p in parts)
    print(line, flush=True)
    LOG.write(line + "\n")
    LOG.flush()


def run(cmd):
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        log(res.stdout[-2000:], res.stderr[-2000:])
        raise SystemExit(f"command failed: {' '.join(cmd[:4])}")


import socket  # noqa: E402

try:
    socket.gethostbyname("huggingface.co")
except OSError:
    raise SystemExit("NO INTERNET on Kaggle: verify your phone number at kaggle.com/settings")

token = INPUTS.get("hf_token", "")
if not token:
    try:
        from kaggle_secrets import UserSecretsClient

        token = UserSecretsClient().get_secret("HF_TOKEN")
    except Exception:  # noqa: BLE001
        token = os.environ.get("HF_TOKEN", "")
if not token:
    raise SystemExit("NO HF_TOKEN: accept the terms at huggingface.co/ai4bharat/IndicF5, create a Read token at "
                     "huggingface.co/settings/tokens, and add the line HF_TOKEN=<token> to the .env file")
os.environ["HF_TOKEN"] = token

os.makedirs("/tmp/in", exist_ok=True)
REF = "/tmp/in/ref.flac"
with open(REF, "wb") as f:
    f.write(base64.b64decode(INPUTS["ref.flac"]))

# transformers 4.49: newer versions build models on a "meta" device, which IndicF5's vocoder setup can't run under
run([sys.executable, "-m", "pip", "install", "-q", "git+https://github.com/ai4bharat/IndicF5.git", "uroman", "soundfile",
     "transformers==4.49.0"])
log("packages ready")

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
import torchaudio  # noqa: E402
from transformers import AutoModel  # noqa: E402

log("GPU:", torch.cuda.get_device_name(0))
ref_wav = "/tmp/in/ref.wav"
audio, sr = sf.read(REF, dtype="float32")
sf.write(ref_wav, audio, sr)
try:
    model = AutoModel.from_pretrained("ai4bharat/IndicF5", trust_remote_code=True, token=token)
except Exception as e:  # noqa: BLE001
    if "401" in str(e) or "403" in str(e) or "gated" in str(e).lower():
        raise SystemExit("HF TOKEN REFUSED: open huggingface.co/ai4bharat/IndicF5 while signed in and accept its "
                         "terms, and check the token in .env is a valid Read token")
    raise
model = model.to("cuda")
log("IndicF5 ready")

# --- forced aligner (MMS, trained on 1,100+ languages; works on romanised text) ---
import uroman as ur  # noqa: E402

bundle = torchaudio.pipelines.MMS_FA
aligner = bundle.get_model(with_star=False).to("cuda")
tokenizer, align = bundle.get_tokenizer(), bundle.get_aligner()
DICT = bundle.get_dict(star=None)
uroman = ur.Uroman()


def romanise(word):
    r = uroman.romanize_string(word).lower()
    return "".join(ch for ch in r if ch in DICT and ch != "-")


def word_times(wav, sr, words):
    """((start, end) seconds of each word, None where a word can't be aligned) and a clarity score:
    how confidently the aligner hears the written words in the audio (0-1)."""
    wave = torch.from_numpy(wav).unsqueeze(0)
    if sr != bundle.sample_rate:
        wave = torchaudio.functional.resample(wave, sr, bundle.sample_rate)
    roman = [romanise(w) for w in words]
    idx = [i for i, r in enumerate(roman) if r]
    if not idx:
        return [None] * len(words), 0.0
    with torch.inference_mode():
        emission, _ = aligner(wave.to("cuda"))
    spans = align(emission[0], tokenizer([roman[i] for i in idx]))
    ratio = wave.shape[1] / emission.shape[1] / bundle.sample_rate
    out = [None] * len(words)
    scores = []
    for i, s in zip(idx, spans):
        out[i] = (s[0].start * ratio, s[-1].end * ratio)
        scores += [float(tok.score) for tok in s]
    return out, float(np.mean(scores)) if scores else 0.0


LABELS = bundle.get_labels(star=None)


def heard_roman(wav, sr, with_times=False):
    """What the aligner model itself hears (romanised letters, greedy decoding): used to catch words
    that were spoken but are not in the line. with_times: also each letter's time in seconds."""
    wave = torch.from_numpy(wav).unsqueeze(0)
    if sr != bundle.sample_rate:
        wave = torchaudio.functional.resample(wave, sr, bundle.sample_rate)
    with torch.inference_mode():
        emission, _ = aligner(wave.to("cuda"))
    per_frame = wave.shape[1] / emission.shape[1] / bundle.sample_rate
    ids = emission[0].argmax(-1).tolist()
    out, times, last = [], [], None
    for f, i in enumerate(ids):
        if i != last and i != 0 and LABELS[i].isalpha():
            out.append(LABELS[i])
            times.append(f * per_frame)
        last = i
    return ("".join(out), times) if with_times else "".join(out)


def own_span(wav, sr, text):
    """(start, end) seconds of the line's own words, from where what is heard first and last
    matches the line: extra words spoken before or after it fall outside."""
    import difflib

    want = "".join(romanise(w.strip(".,;:!?")) for w in text.split())
    got, times = heard_roman(wav, sr, with_times=True)
    blocks = [b for b in difflib.SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks() if b.size >= 4]
    # the line's first letters (a stray match inside the extra words is not its start)
    first = next((b for b in blocks if b.a <= 6), None)
    last = next((b for b in reversed(blocks) if b.a + b.size >= len(want) - 6), None)
    if not first or not last or last.b + last.size <= first.b:
        return None
    return times[first.b], times[last.b + last.size - 1]


def extra_speech(wav, sr, text):
    """Letters heard that the line doesn't have, in the longest run. IndicF5 sometimes speaks the
    end of its reference recording inside a line ("இந்த பிள்ளையார் சிறப்புதான் எனக்கு தோண்றது" was
    heard in most Periyava Shorts, Oct-Dec 2026): a take with such a run is not used."""
    import difflib

    want = "".join(romanise(w.strip(".,;:!?")) for w in text.split())
    got = heard_roman(wav, sr)
    worst = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, want, got, autojunk=False).get_opcodes():
        if op == "insert" or (op == "replace" and (j2 - j1) > (i2 - i1)):
            worst = max(worst, (j2 - j1) - (i2 - i1 if op == "replace" else 0))
    return worst, got


def fill_gaps(times, words, total):
    """Words the aligner couldn't place share the time between their aligned neighbours."""
    times = list(times)
    i = 0
    while i < len(times):
        if times[i] is None:
            j = i
            while j < len(times) and times[j] is None:
                j += 1
            start = times[i - 1][1] if i > 0 else 0.0
            end = times[j][0] if j < len(times) else total
            weights = np.array([max(1, len(w)) for w in words[i:j]], float)
            edges = start + np.concatenate([[0], np.cumsum(weights / weights.sum())]) * max(0.0, end - start)
            for k in range(i, j):
                times[k] = (float(edges[k - i]), float(edges[k - i + 1]))
            i = j
        else:
            i += 1
    return times


def trim(wav, sr, db=-48.0, lead=0.06, tail=0.30):
    """Cut the silence before the line, but keep the voice's natural trailing-off after the last
    word (a generous tail, eased out), so a sentence ends the way he ends it, not chopped."""
    frame = int(sr * 0.01)
    n = len(wav) // frame
    rms = np.sqrt((wav[: n * frame].reshape(n, frame) ** 2).mean(axis=1) + 1e-12)
    loud = np.nonzero(rms > rms.max() * 10 ** (db / 20))[0]
    if not len(loud):
        return wav
    a = max(0, loud[0] * frame - int(lead * sr))
    b = min(len(wav), (loud[-1] + 1) * frame + int(tail * sr))
    out = wav[a:b].copy()
    fade = min(len(out), int(0.12 * sr))
    out[-fade:] *= np.linspace(1.0, 0.0, fade) ** 2
    return out


_ref = audio if audio.ndim == 1 else audio.mean(axis=1)
_, ref_score = word_times(_ref.astype(np.float32), sr, [w.strip(".,;:!?") for w in INPUTS["ref_text"].split()])
log(f"reference transcript fit: {ref_score:.2f} (how well the written words match the reference recording)")

SPEED = float(INPUTS.get("speed", 1.0))            # below 1 = slower, with room for his pauses
TAKES = int(INPUTS.get("takes", 1))                # each line is spoken this many times; the clearest is kept
STEPS = int(INPUTS.get("steps", 32))               # refinement steps (more = cleaner articulation, slower)
CFG = float(INPUTS.get("cfg", 2.0))                # how strictly the speech follows the written words
try:
    # The model directly, so pace and quality can be set (IndicF5's own wrapper fixes them)
    from f5_tts.infer.utils_infer import infer_process, preprocess_ref_audio_text

    REF_AUDIO, REF_TEXT = preprocess_ref_audio_text(ref_wav, INPUTS["ref_text"])

    def speak(text, seed):
        torch.manual_seed(seed)
        return infer_process(REF_AUDIO, REF_TEXT, text, model.ema_model, model.vocoder, mel_spec_type="vocos",
                             speed=SPEED, nfe_step=STEPS, cfg_strength=CFG, device="cuda")[0]

    speak("வணக்கம்.", 0)
    log(f"direct synthesis: speed {SPEED}, {TAKES} take(s) a line, {STEPS} steps, cfg {CFG}")
except Exception as e:  # noqa: BLE001 -- wrapper changed: use it as published (fixed speed)
    log(f"direct synthesis unavailable ({str(e)[:200]}); using the model's own wrapper")

    def speak(text, seed):
        torch.manual_seed(seed)
        return model(text, ref_audio_path=ref_wav, ref_text=INPUTS["ref_text"])

folder = "/tmp/voice"
os.makedirs(folder, exist_ok=True)
LEAK = int(INPUTS.get("max_extra_letters", 4))     # more letters than this heard beyond the line = words not in it
leaks = 0
for n, text in enumerate(INPUTS["lines"], 1):
    t = time.time()
    words = text.split()
    best = None
    take = 0
    while take < TAKES or (best[4] > LEAK and take < TAKES + 5):   # up to 5 more takes for a clean one
        wav = np.asarray(speak(text, int(INPUTS.get("seed", 0)) + 1000 * n + take))   # each run its own takes
        if wav.dtype == np.int16:
            wav = wav.astype(np.float32) / 32768.0
        wav = trim(wav.astype(np.float32).squeeze(), 24000)
        times, score = word_times(wav, 24000, [w.strip(".,;:!?") for w in words])
        extra, got = extra_speech(wav, 24000, text)
        span = own_span(wav, 24000, text) if extra > 2 else None
        if span:
            # extra words before or after the line (most often the end of the reference recording
            # spoken again at the start): keep only the line's own words, then judge it again
            a_, b_ = max(0, int((span[0] - 0.12) * 24000)), min(len(wav), int((span[1] + 0.45) * 24000))
            cut = wav[a_:b_].copy()
            fade = min(len(cut), int(0.12 * 24000))
            cut[-fade:] *= np.linspace(1.0, 0.0, fade) ** 2
            cut_extra, cut_got = extra_speech(cut, 24000, text)
            if cut_extra < extra:
                log(f"line {n} take {take + 1}: cut to its own words ({len(wav) / 24000:.1f} s -> {len(cut) / 24000:.1f} s), "
                    f"extra letters {extra} -> {cut_extra}")
                wav, extra, got = cut, cut_extra, cut_got
                times, score = word_times(wav, 24000, [w.strip(".,;:!?") for w in words])
        if extra > LEAK:
            log(f"line {n} take {take + 1}: {extra} letters not in the line were spoken ({got[:80]}); not used")
        # a clean take always beats one with extra words; among equals the clearest wins
        key = (extra <= LEAK, score)
        if best is None or key > (best[4] <= LEAK, best[2]):
            best = (wav, times, score, take, extra)
        take += 1
    wav, times, score, take, extra = best
    if extra > LEAK:
        leaks += 1
        log(f"LEAK: line {n} still has extra words after {take} takes")
    log(f"line {n}: extra letters {extra} (heard {extra_speech(wav, 24000, text)[1][:90]})")
    times = fill_gaps(times, words, len(wav) / 24000)
    sf.write(os.path.join(folder, f"line_{n:02d}.wav"), wav, 24000, subtype="PCM_16")
    with open(os.path.join(folder, f"line_{n:02d}.json"), "w", encoding="utf-8") as f:
        json.dump({"text": text, "sample_rate": 24000, "duration": len(wav) / 24000, "clarity": score,
                   "words": [[w, s, e] for w, (s, e) in zip(words, times)]}, f, ensure_ascii=False)
    log(f"line {n}/{len(INPUTS['lines'])}: {len(wav) / 24000:.1f} s, clarity {score:.2f} (take {take + 1} of {TAKES}, "
        f"{time.time() - t:.0f} s)")

with zipfile.ZipFile(os.path.join(OUT, "voice.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    for name in sorted(os.listdir(folder)):
        z.write(os.path.join(folder, name), name)
if leaks:
    # no voice.zip: the Short is not made with words Periyava's script doesn't have
    os.remove(os.path.join(OUT, "voice.zip"))
    raise SystemExit(f"{leaks} line(s) kept speaking words that are not in the script")
log(f"done in {time.time() - T0:.0f} s")

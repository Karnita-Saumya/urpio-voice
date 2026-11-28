"""Find speech segments in an audio file and estimate how many speakers there are.

How it works (simple version):
1. ffmpeg decodes the audio into raw numbers.
2. We find the loud parts (speech) and the quiet parts (pauses).
3. For each speech chunk we measure pitch (how high/low the voice is) and
   MFCCs (a fingerprint of the voice's "tone colour").
4. We try to split the chunks into 2 groups. If the groups are clearly
   different, there are probably 2 speakers; if not, probably 1.

Usage:  python analyze_audio.py "audio 1.aac"
"""
import subprocess
import sys

import numpy as np
from scipy.fft import dct
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

SR = 8000
FRAME = int(0.025 * SR)  # 25 ms
HOP = int(0.010 * SR)    # 10 ms


def load(path):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


def frames(x):
    n = 1 + (len(x) - FRAME) // HOP
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(n)[:, None]
    return x[idx]


def mel_filterbank(n_fft, n_mels=26, fmin=200, fmax=3600):
    def hz2mel(f): return 2595 * np.log10(1 + f / 700)
    def mel2hz(m): return 700 * (10 ** (m / 2595) - 1)
    mels = np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2)
    bins = np.floor((n_fft + 1) * mel2hz(mels) / SR).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1))
    for i in range(1, n_mels + 1):
        l, c, r = bins[i - 1], bins[i], bins[i + 1]
        fb[i - 1, l:c] = (np.arange(l, c) - l) / max(c - l, 1)
        fb[i - 1, c:r] = (r - np.arange(c, r)) / max(r - c, 1)
    return fb


def pitch(frame):
    """Rough pitch (Hz) by autocorrelation; 0 if unvoiced."""
    f = frame - frame.mean()
    ac = np.correlate(f, f, mode="full")[len(f) - 1:]
    if ac[0] <= 0:
        return 0.0
    lo, hi = SR // 400, SR // 70  # search 70-400 Hz
    lag = lo + np.argmax(ac[lo:hi])
    return SR / lag if ac[lag] / ac[0] > 0.45 else 0.0


def main(path):
    x = load(path)
    fr = frames(x)
    win = np.hamming(FRAME)
    energy_db = 10 * np.log10(np.mean(fr ** 2, axis=1) + 1e-10)

    # Speech = frames clearly louder than the background noise.
    noise = np.percentile(energy_db, 10)
    speech = energy_db > noise + 12

    # Group speech frames into segments; bridge pauses shorter than 0.3 s.
    segs, start, gap = [], None, 0
    for i, s in enumerate(speech):
        if s:
            if start is None:
                start = i
            gap = 0
        elif start is not None:
            gap += 1
            if gap > 30:
                segs.append((start, i - gap))
                start, gap = None, 0
    if start is not None:
        segs.append((start, len(speech) - 1))
    segs = [(a, b) for a, b in segs if (b - a) * HOP / SR >= 0.6]

    # Features per segment.
    n_fft = 256
    fb = mel_filterbank(n_fft)
    feats, info = [], []
    for a, b in segs:
        f = fr[a:b + 1]
        spec = np.abs(np.fft.rfft(f * win, n_fft)) ** 2
        mfcc = dct(np.log(spec @ fb.T + 1e-10), norm="ortho", axis=1)[:, 1:13]
        voiced = [p for p in (pitch(k) for k in f[::2]) if p > 0]
        f0 = float(np.median(voiced)) if len(voiced) > 5 else np.nan
        if np.isnan(f0):
            continue
        feats.append(np.concatenate([mfcc.mean(0), [f0 / 10]]))
        info.append((a * HOP / SR, b * HOP / SR, f0, float(energy_db[a:b + 1].mean())))

    if len(feats) < 4:
        f0s = [i[2] for i in info]
        print(f"\n=== {path}: only {len(info)} speech chunk(s); pitch per chunk: "
              + ", ".join(f"{f:.0f} Hz" for f in f0s) + " (too few chunks to split into groups)")
        return
    X = StandardScaler().fit_transform(np.array(feats))
    km = KMeans(n_clusters=2, n_init=20, random_state=0).fit(X)
    labels = km.labels_
    sil = silhouette_score(X, labels)
    f0s = np.array([i[2] for i in info])
    dur = np.array([i[1] - i[0] for i in info])
    med = [np.median(f0s[labels == k]) for k in (0, 1)]
    share = [dur[labels == k].sum() / dur.sum() for k in (0, 1)]

    total = len(x) / SR
    print(f"\n=== {path}  ({total:.1f} s, {len(info)} speech chunks, "
          f"{dur.sum():.0f} s of speech) ===")
    print(f"Overall median pitch: {np.median(f0s):.0f} Hz  (pitch spread, IQR: "
          f"{np.percentile(f0s, 75) - np.percentile(f0s, 25):.0f} Hz)")
    print(f"2-group split -> group A: pitch {med[0]:.0f} Hz, {share[0]*100:.0f}% of speech | "
          f"group B: pitch {med[1]:.0f} Hz, {share[1]*100:.0f}% of speech")
    print(f"Separation score (silhouette, 0=no real groups, >0.35=clear groups): {sil:.2f}")
    two = sil > 0.30 and abs(med[0] - med[1]) > 30 and min(share) > 0.10
    print("VERDICT:", "LIKELY TWO SPEAKERS" if two else "LIKELY ONE SPEAKER")
    print("\nTimeline  (start-end s | pitch Hz | loudness dB | group)")
    for (s, e, f0, db), lab in zip(info, labels):
        print(f"  {s:6.1f}-{e:6.1f} | {f0:4.0f} | {db:6.1f} | {'AB'[lab]}")


if __name__ == "__main__":
    for p in sys.argv[1:]:
        main(p)

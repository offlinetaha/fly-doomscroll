import random
import threading
import time
import math
import numpy as np
import torch
import tkinter as tk
import flydnet as fd

# ------------------------------------------------------------------
# 1. Real FlyWire Mushroom Body (PN -> KC)
# ------------------------------------------------------------------
print("Loading mushroom body from FlyWire...")
mb = fd.Circuit.from_flywire()
layer = fd.ConnectomeLayer(
    mb, "PN", "KC",
    t_ms=20,
    gains={"PN>KC": 2.0},
    input_mode="regular"
)
print("Loaded! Opening visual window...")

# ------------------------------------------------------------------
# 2. State shared between brain thread and UI
# ------------------------------------------------------------------
state = {
    "running": True,
    "step": 0,
    "clip_idx": 0,
    "stay_frames": 0,
    "novelty": 1.0,
    "watch_bonus": 0.0,
    "scrolls": 0,
    "dopamine_hits": 0,
    "dopamine_flash": 0.0,     # 1.0 -> decays to 0
    "scroll_anim": 0.0,        # 0..1 swipe animation
    "scroll_pending": False,
    "kc_bins": np.zeros(64, dtype=np.float32),
    "binge_streak": 0,
    "last_event": "Watching...",
}

# ------------------------------------------------------------------
# 3. Feed: reels that start interesting and habituate
# ------------------------------------------------------------------
class VisualFeed:
    def __init__(self, n_items=2000):
        self.items = [torch.rand(344) * 100.0 for _ in range(n_items)]
        self.boring = torch.rand(344) * 10.0
        self.idx = 0
        self.stay_frames = 0

    def current_frame(self):
        base = self.items[self.idx]
        alpha = max(0.0, 1.0 - self.stay_frames / 15.0)
        return base * alpha + self.boring * (1.0 - alpha)

    def next_item(self):
        self.idx = (self.idx + 1) % len(self.items)
        self.stay_frames = 0

env = VisualFeed()

# ------------------------------------------------------------------
# 4. Variable-ratio dopamine scheduler
# ------------------------------------------------------------------
class VRScheduler:
    def __init__(self, mean_ratio=6.0):
        self.mean_ratio = mean_ratio
        self.next_reward = self._sample()

    def _sample(self):
        return 1 + int(random.expovariate(1.0 / self.mean_ratio))

    def step(self, stayed):
        if not stayed:
            return False
        self.next_reward -= 1
        if self.next_reward <= 0:
            self.next_reward = self._sample()
            return True
        return False

scheduler = VRScheduler(mean_ratio=6.0)

# ------------------------------------------------------------------
# 5. Brain simulation thread
# ------------------------------------------------------------------
def brain_loop():
    base_threshold = 0.05
    scroll_threshold = base_threshold
    prev_kc = None

    while state["running"]:
        step = state["step"] + 1
        state["step"] = step

        pn = env.current_frame().unsqueeze(0)
        kc = layer(pn)

        if prev_kc is None:
            novelty = 1.0
        else:
            novelty = float((kc - prev_kc).abs().mean().item())
        prev_kc = kc.copy()

        # Downsample KC activity for the 64-bar brain visual
        try:
            kc_np = np.asarray(kc.numpy() if hasattr(kc, "numpy") else kc, dtype=np.float32).reshape(-1)
            if kc_np.size >= 64:
                bins = kc_np[: (kc_np.size // 64) * 64].reshape(64, -1).mean(axis=1)
                state["kc_bins"] = np.abs(bins)
        except Exception:
            pass

        effective_threshold = scroll_threshold * (1.0 + state["watch_bonus"])
        max_watch = 25 + int(state["watch_bonus"] * 15)

        if novelty < effective_threshold or env.stay_frames >= max_watch:
            env.next_item()
            prev_kc = None
            stayed = False
            state["scrolls"] += 1
            state["scroll_pending"] = True
            state["last_event"] = "Swiped up! (bored)"
            state["watch_bonus"] = max(0.0, state["watch_bonus"] * 0.7)
            state["binge_streak"] += 1
        else:
            env.stay_frames += 1
            stayed = True

        if scheduler.step(stayed):
            state["dopamine_hits"] += 1
            state["watch_bonus"] = min(3.0, state["watch_bonus"] + 0.5)
            state["dopamine_flash"] = 1.0
            state["last_event"] = "DOPAMINE HIT! Stayed longer!"

        state["clip_idx"] = env.idx
        state["stay_frames"] = env.stay_frames
        state["novelty"] = novelty

        time.sleep(0.03)  # let UI breathe

thread = threading.Thread(target=brain_loop, daemon=True)
thread.start()

# ------------------------------------------------------------------
# 6. Tkinter Visual UI: Phone Feed + Fly + Brain/Dopamine HUD
# ------------------------------------------------------------------
root = tk.Tk()
root.title("FlyWire Mushroom Body — Addicted Fly Doomscroll Simulation")
root.geometry("980x640")
root.configure(bg="#0f0f17")

W, H = 980, 640
canvas = tk.Canvas(root, width=W, height=H, bg="#0f0f17", highlightthickness=0)
canvas.pack(fill="both", expand=True)

# Reel definitions (fake Shorts / TikTok brainrot)
REELS = [
    ("🔥", "#ff0055", "#220011", "POV: You are a fly watching 10s brainrot"),
    ("🐸", "#00e676", "#002211", "Wait for it... frog jumpscare #wholesome"),
    ("🚀", "#2979ff", "#001133", "Top 5 dopamine hacks scientists HATE"),
    ("😺", "#ffab00", "#221100", "Cat vibing to 8-bit phonk (loop)"),
    ("🧠", "#aa00ff", "#150022", "Can a fruit fly get addicted to scrolling?"),
    ("🍕", "#ff3d00", "#220800", "ASMR cheese pull for insect brains"),
    ("👾", "#00e5ff", "#001a1f", "NPC fly glitches into the feed"),
    ("🤖", "#ffea00", "#1f1f00", "AI generated reels for Drosophila"),
]

FONT_BIG = ("Segoe UI", 15, "bold")
FONT_MED = ("Segoe UI", 11, "bold")
FONT_SM  = ("Consolas", 10)

frame_tick = 0

def draw():
    global frame_tick
    frame_tick += 1
    canvas.delete("all")

    # Decay dopamine flash and scroll swipe animation
    if state["dopamine_flash"] > 0:
        state["dopamine_flash"] = max(0.0, state["dopamine_flash"] - 0.06)
    if state["scroll_anim"] > 0:
        state["scroll_anim"] = max(0.0, state["scroll_anim"] - 0.09)

    # Trigger swipe animation on scroll
    if state["scroll_pending"]:
        state["scroll_anim"] = 1.0
        state["scroll_pending"] = False

    # --------------------------------------------------------------
    # Background dopamine flash
    # --------------------------------------------------------------
    if state["dopamine_flash"] > 0.02:
        glow = state["dopamine_flash"]
        r = int(15 + 60 * glow)
        g = int(15 + 45 * glow)
        b = int(23 + 20 * glow)
        canvas.configure(bg=f"#{r:02x}{g:02x}{b:02x}")

    # --------------------------------------------------------------
    # LEFT: Phone Screen (Doomscroll Reel)
    # --------------------------------------------------------------
    px, py, pw, ph = 40, 40, 310, 550
    canvas.create_rectangle(px - 8, py - 8, px + pw + 8, py + ph + 8,
                            fill="#222233", outline="#555577", width=3)
    canvas.create_rectangle(px, py, px + pw, py + ph,
                            fill="#000000", outline="#111122")

    # Reel content
    clip_idx = state["clip_idx"] % len(REELS)
    emoji, col1, col2, caption = REELS[clip_idx]

    # Swipe animation offset
    swipe_offset = int(state["scroll_anim"] * 220)

    # Draw current reel (sliding up when scrolling)
    y_cur = py + 30 - swipe_offset
    canvas.create_rectangle(px + 6, y_cur, px + pw - 6, y_cur + ph - 60,
                            fill=col2, outline=col1, width=2)

    # Animated bouncing shapes inside reel
    cx = px + pw // 2
    cy = y_cur + 180 + int(math.sin(frame_tick * 0.15 + clip_idx) * 20)
    canvas.create_oval(cx - 55, cy - 55, cx + 55, cy + 55, fill=col1, outline="#ffffff", width=2)
    canvas.create_text(cx, cy, text=emoji, font=("Segoe UI Emoji", 42))

    # Fake short-video UI overlays
    canvas.create_text(px + 16, y_cur + 20, text=f"Reel #{clip_idx + 1}",
                       anchor="nw", fill="#ffffff", font=FONT_MED)
    canvas.create_text(px + pw // 2, y_cur + ph - 95, text=caption,
                       width=pw - 30, fill="#ffffff", font=FONT_SM, justify="center")

    # Scroll progress bar
    stay = state["stay_frames"]
    max_watch = max(1, 25 + int(state["watch_bonus"] * 15))
    frac = min(1.0, stay / max_watch)
    bar_w = int((pw - 24) * frac)
    canvas.create_rectangle(px + 12, py + ph - 28, px + pw - 12, py + ph - 16,
                            fill="#222233", outline="#444466")
    canvas.create_rectangle(px + 12, py + ph - 28, px + 12 + bar_w, py + ph - 16,
                            fill="#ff0055" if frac < 0.8 else "#ffaa00")

    # Swipe arrow hint
    if state["scroll_anim"] > 0.05:
        canvas.create_text(cx, py + 16, text="▲ SWIPING NEXT REEL ▲",
                           fill="#00ffcc", font=FONT_SM)

    # --------------------------------------------------------------
    # RIGHT TOP: The Fly (watching phone, brain sparks)
    # --------------------------------------------------------------
    fx, fy = 620, 210
    canvas.create_text(fx, 55, text="DROSOPHILA MELANOGASTER (Mushroom Body LIF)",
                       fill="#9aa4ff", font=FONT_MED)

    # Head & Eyes
    eye_glow = "#ffee00" if state["dopamine_flash"] > 0.1 else "#ff3344"
    canvas.create_oval(fx - 62, fy - 42, fx - 22, fy - 2, fill=eye_glow, outline="#ffffff", width=2)
    canvas.create_oval(fx + 22, fy - 42, fx + 62, fy - 2, fill=eye_glow, outline="#ffffff", width=2)
    canvas.create_oval(fx - 50, fy - 30, fx - 34, fy - 14, fill="#111111")
    canvas.create_oval(fx + 34, fy - 30, fx + 50, fy - 14, fill="#111111")

    # Body
    canvas.create_oval(fx - 48, fy - 15, fx + 48, fy + 75, fill="#4c5c78", outline="#aabbdd", width=2)
    # Stripes
    for sy in (fy + 15, fy + 35, fy + 55):
        canvas.create_arc(fx - 45, sy - 10, fx + 45, sy + 15,
                          start=200, extent=140, style="arc", outline="#1c2638", width=3)

    # Wings
    canvas.create_oval(fx - 115, fy - 10, fx - 30, fy + 45, fill="#cfe3ff", outline="#88aaff")
    canvas.create_oval(fx + 30, fy - 10, fx + 115, fy + 45, fill="#cfe3ff", outline="#88aaff")

    # Little fly legs holding tiny phone
    canvas.create_line(fx - 45, fy + 55, fx - 95, fy + 95, fill="#aabbdd", width=3)
    canvas.create_line(fx + 45, fy + 55, fx + 95, fy + 95, fill="#aabbdd", width=3)
    canvas.create_rectangle(fx - 20, fy + 75, fx + 20, fy + 125,
                            fill="#111827", outline="#38bdf8", width=2)
    canvas.create_text(fx, fy + 100, text="📱", font=("Segoe UI Emoji", 14))

    # Mushroom body KC activity bars
    bx, by = 560, 380
    canvas.create_text(bx, by - 16, text="Mushroom Body KC Activity (64 bins)",
                       anchor="nw", fill="#88ffcc", font=FONT_SM)
    bins = state["kc_bins"]
    bmax = float(bins.max()) if bins.size and bins.max() > 1e-6 else 1.0
    for i in range(64):
        val = min(1.0, float(bins[i]) / bmax) if i < len(bins) else 0
        bh = int(val * 55) + 2
        x0 = bx + i * 5
        color = "#00ffcc" if state["dopamine_flash"] < 0.2 else "#ffee00"
        canvas.create_rectangle(x0, by + 60 - bh, x0 + 3, by + 60, fill=color, outline="")

    # --------------------------------------------------------------
    # RIGHT BOTTOM: HUD Metrics
    # --------------------------------------------------------------
    hx, hy = 560, 470
    canvas.create_rectangle(hx - 10, hy - 10, W - 25, H - 25,
                            fill="#151622", outline="#334466", width=2)

    dop_hits = state["dopamine_hits"]
    scrolls = state["scrolls"]
    bonus = state["watch_bonus"]
    novelty = state["novelty"]

    lines = [
        f"Step: {state['step']:5d}    Clip: #{clip_idx + 1:02d}    Stayed: {stay:2d} frames",
        f"Novelty: {novelty:.3f}    Attention Bonus: +{bonus:.2f}    Scrolls: {scrolls}",
        f"DOPAMINE HITS: {dop_hits}    Binge Streak: {state['binge_streak']}",
        f"Status: {state['last_event']}",
    ]
    for i, line in enumerate(lines):
        col = "#ffdd55" if (i == 2 and state["dopamine_flash"] > 0.1) else "#d8e2ff"
        canvas.create_text(hx + 5, hy + 8 + i * 24, text=line, anchor="nw",
                           fill=col, font=FONT_MED if i < 3 else FONT_SM)

    # Dopamine meter bar
    meter_y = hy + 110
    canvas.create_text(hx + 5, meter_y, text="DOPAMINE / ADDICTION DRIVE",
                       anchor="nw", fill="#ff88cc", font=FONT_SM)
    drive = min(1.0, (bonus / 3.0) * 0.7 + (0.3 if state["dopamine_flash"] > 0.1 else 0.0))
    canvas.create_rectangle(hx + 5, meter_y + 20, W - 45, meter_y + 40,
                            fill="#222233", outline="#555577")
    canvas.create_rectangle(hx + 5, meter_y + 20,
                            hx + 5 + int((W - 50) * drive), meter_y + 40,
                            fill="#ff0088" if drive > 0.5 else "#ffaa33", outline="")

    root.after(30, draw)

draw()
root.protocol("WM_DELETE_WINDOW", lambda: (state.update({"running": False}), root.destroy()))
root.mainloop()
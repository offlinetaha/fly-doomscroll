import random
import numpy as np
import torch
import flydnet as fd

# 1) Load the real FlyWire mushroom body (PN -> KC)
mb = fd.Circuit.from_flywire()
layer = fd.ConnectomeLayer(
    mb, "PN", "KC",
    t_ms=20,                  # smaller window = much faster on CPU
    gains={"PN>KC": 2.0},
    input_mode="regular"
)

# 2) Feed where each clip genuinely becomes boring over time
class DoomscrollFeed:
    def __init__(self, n_items=2000):
        self.items = [torch.rand(344) * 100.0 for _ in range(n_items)]
        self.boring = torch.rand(344) * 10.0   # static "low novelty" baseline
        self.idx = 0
        self.stay_frames = 0

    def current_frame(self):
        base = self.items[self.idx]
        # Start rich, fade toward boring over ~15 frames
        alpha = max(0.0, 1.0 - self.stay_frames / 15.0)
        return base * alpha + self.boring * (1.0 - alpha)

    def next_item(self):
        self.idx = (self.idx + 1) % len(self.items)
        self.stay_frames = 0

env = DoomscrollFeed()

# 3) Variable-ratio dopamine scheduler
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

# 4) Main loop
base_threshold = 0.05
scroll_threshold = base_threshold
watch_bonus = 0          # dopamine temporarily extends attention span
scroll_count = 0
pulse_count = 0

prev_kc = None
print("Running calibrated addicted fly...\n")

for step in range(1, 1001):
    pn = env.current_frame().unsqueeze(0)
    kc = layer(pn)

    if prev_kc is None:
        novelty = 1.0
    else:
        novelty = float((kc - prev_kc).abs().mean().item())
    prev_kc = kc.copy()

    # Effective watch limit grows when dopamine hits happen
    effective_threshold = scroll_threshold * (1.0 + watch_bonus)

    # Scroll if novelty habituated OR watched too long
    if novelty < effective_threshold or env.stay_frames >= 25 + int(watch_bonus * 15):
        env.next_item()
        prev_kc = None
        stayed = False
        scroll_count += 1
        # decay dopamine attention bonus each time we scroll
        watch_bonus = max(0.0, watch_bonus * 0.7)
    else:
        env.stay_frames += 1
        stayed = True

    # Variable-ratio dopamine pulse
    if scheduler.step(stayed):
        pulse_count += 1
        watch_bonus = min(3.0, watch_bonus + 0.5)  # stay longer after reward

    if step % 50 == 0:
        print(
            f"step {step:4d} | clip={env.idx:3d} | stayed={env.stay_frames:2d} | "
            f"novelty={novelty:.3f} | bonus={watch_bonus:.2f} | "
            f"scrolls={scroll_count:3d} | dopamine={pulse_count:3d}"
        )

print("\nDone.")
print(f"Total scrolls: {scroll_count}, Total dopamine pulses: {pulse_count}")
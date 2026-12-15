"""Animate a demo blink program on the ray-traced board and save it as a GIF.

    blender -b --python tools/render_blink.py -- /tmp/board.glb renders/blink.gif

Light adds up, so each LED is ray-traced once on its own with render_glow.py,
plus once with only the room light. Every animation frame is then the room
render plus each LED's render times its PWM duty. Needs ImageMagick for the GIF.

The demo keeps to what the board and firmware can do: 32 frames a second, the
firmware's brightness levels and gamma table (50% peak duty), and D4 and D5
always equal, because they share TIM1 CH4. It is close to, but not the same
as, the patterns in firmware-snowflake; the simulator page in sim/ runs those.
"""
import os
import subprocess
import sys
import tempfile

import bpy
import numpy as np

ARGS = sys.argv[sys.argv.index('--') + 1:]
GLB, OUT = ARGS[0], ARGS[1]
HERE = os.path.dirname(os.path.abspath(__file__))
WIDTH, SAMPLES, AMBIENT = 480, 256, 0.25
BLOOM = 0.35                    # share of each LED's light spread into a halo
FPS, SKIP = 32, 2               # firmware frame rate; the GIF keeps every SKIP-th frame

# ---- the firmware's brightness model (firmware/main.c) --------------------
LEVEL_MAX = 32
GAMMA = (0, 1, 1, 1, 1, 2, 3, 5, 6, 8, 10, 12, 15, 18, 21, 24, 28,
         32, 36, 41, 46, 51, 56, 62, 68, 74, 81, 88, 95, 103, 111, 119, 128)

# PWM channels, and the arms (numbered as ARMS in render_glow.py) each drives:
# top; upper pair D4+D5 on one channel; lower pair D2, D1; bottom.
TOP, UPPER, LOWER_R, LOWER_L, BOTTOM = range(5)
CHANNEL_ARMS = {TOP: (0,), UPPER: (1, 5), LOWER_R: (2,), LOWER_L: (4,), BOTTOM: (3,)}
ROWS = ((TOP,), (UPPER,), (LOWER_R, LOWER_L), (BOTTOM,))    # top to bottom


def triangle(t, period):
    t &= period - 1
    return period - t if t > period // 2 else t


def cascade(t, level):
    """A light runs down the snowflake, row by row."""
    for row, channels in enumerate(ROWS):
        fall = 3 * (32 - triangle(t - row * 12, 64))
        for c in channels:
            level[c] = LEVEL_MAX - fall if fall < LEVEL_MAX else 0


def breathing(t, level):
    """All fade up and down together, 4 s per breath."""
    level[:] = [triangle(t, 128) >> 1] * 5


class Twinkle:
    """Channels flash at random and fade out."""
    lfsr = 0xACE1

    def __call__(self, t, level):
        level[:] = [v - 3 if v > 3 else 0 for v in level]
        self.lfsr = (self.lfsr >> 1) ^ (-(self.lfsr & 1) & 0xB400)
        if self.lfsr & 3 == 0:
            level[(self.lfsr >> 8) % 5] = LEVEL_MAX


PROGRAM = ((cascade, 128), (breathing, 128), (Twinkle(), 128))    # (pattern, frames)


def duties():
    """Per frame, the light from each of the six arms as a share of full on."""
    for pattern, frames in PROGRAM:
        level = [0] * 5
        for t in range(frames):
            pattern(t, level)
            arms = [0.0] * 6
            for channel, value in enumerate(level):
                for arm in CHANNEL_ARMS[channel]:
                    arms[arm] = GAMMA[value] / 256
            yield arms


# ---- rendering ------------------------------------------------------------
def render(path, *options):
    subprocess.run([bpy.app.binary_path, '-b', '--python', os.path.join(HERE, 'render_glow.py'),
                    '--', GLB, path, '--view', 'angle', '--width', str(WIDTH),
                    '--samples', str(SAMPLES), *options],
                   check=True, stdout=subprocess.DEVNULL)
    image = bpy.data.images.load(path)
    w, h = image.size
    pixels = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return pixels.reshape(h, w, 4)


def blur(image, sigma):
    h, w = image.shape[:2]
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :]
    kernel = np.exp(-2 * (np.pi * sigma) ** 2 * (fx ** 2 + fy ** 2))
    return np.fft.irfft2(np.fft.rfft2(image, axes=(0, 1)) * kernel[..., None], s=(h, w), axes=(0, 1))


with tempfile.TemporaryDirectory() as tmp:
    room = render(os.path.join(tmp, 'room.exr'), '--lit', 'none', '--ambient', str(AMBIENT))
    leds = []
    for arm in range(6):
        led = render(os.path.join(tmp, 'led%d.exr' % arm), '--lit', str(arm))
        halo = 0.5 * blur(led, WIDTH / 120) + 0.5 * blur(led, WIDTH / 30)
        led = (1 - BLOOM) * led + BLOOM * halo
        led[..., 3] = 0
        leds.append(led.astype(np.float32))

    h, w = room.shape[:2]
    scene = bpy.context.scene
    scene.render.image_settings.file_format = 'PNG'
    frame = bpy.data.images.new('frame', w, h, float_buffer=True)
    frame.colorspace_settings.name = 'Linear Rec.709'

    def save(pixels, path):
        pixels[..., 3] = 1
        frame.pixels.foreach_set(pixels.ravel())
        frame.save_render(path, scene=scene)

    names = []
    for n, arms in enumerate(duties()):
        if n % SKIP:
            continue
        # full on in render_glow.py is a steady LED; the firmware's peak is 50% duty
        names.append(os.path.join(tmp, 'f%04d.png' % n))
        save(room + sum(2 * duty * led for duty, led in zip(arms, leds)), names[-1])

    delay = '%d' % round(SKIP * 100 / FPS)
    subprocess.run(['magick', '-delay', delay, '-loop', '0', *names,
                    '-layers', 'Optimize', OUT], check=True)
print('wrote', OUT, len(names), 'frames')

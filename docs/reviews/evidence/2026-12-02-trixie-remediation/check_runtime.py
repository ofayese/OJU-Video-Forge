import curses
import os
import ssl
import tempfile

print(f"ssl: {ssl.OPENSSL_VERSION}")
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "tone.wav")
    import soundfile as sf
    import numpy as np

    sf.write(path, np.zeros(800, dtype="int16"), 16000)
    data, rate = sf.read(path, dtype="int16")
    assert rate == 16000 and len(data) == 800, (rate, len(data))
    print(f"soundfile: wrote+read {len(data)} frames @ {rate} Hz")

# curses is used by an interactive code path only; importing proves the module
# is present and links against the shipped libncursesw6.
print(f"curses: version {curses.version}")

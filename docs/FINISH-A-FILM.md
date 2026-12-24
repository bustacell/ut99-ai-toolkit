<!-- Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync. -->
# Before a film goes out

Run both checks on the finished file, after the last cut and the last encode (FFmpeg, `opencv-python`, `numpy`):

```
python tools/flash_check.py FILM.mp4      more than three flashes a second can trigger seizures; names the seconds
python tools/av_sync.py FILM.mp4          does every hit sound when it is seen?
python tools/fit_size.py FILM.mp4 --mb 30      if needed: a copy under a size limit (chat, mail)
```

| Exit code | `flash_check.py` | `av_sync.py` |
|---|---|---|
| 0 | passed | passed; look yourself at moments it lists as not measured |
| 1 | too many flashes, or an error | sound too early or too late, or an error (such as a film without sound) |
| 2 | wrong command line | **not measured, which is not a pass** (or a wrong command line) |

- **Too many flashes:** fewer of them, a smaller or darker area, or a slower fade. Then check again.
- **Not measured:** name some hits yourself (`--at 12.4,30.2`), or give the effects without the music
  (`--audio EFFECTS.wav`, starting with the film). If that fails too, tell the user that the sync is unchecked.
- A film without sound needs no sync check; say so.

## For films longer than a reel

- **Rehearse small, with sound.** Render the whole film at about 640 pixels with the real sound and settle every cut
  there. The long render only repeats it.
- **Every picture is a pure function of time.** Nothing carries over from frame to frame, no random numbers without a
  seed. Only then can a piece be rendered again, or several at once, without a visible joint.
- **Render in pieces that can restart.** Write each piece under a temporary name and rename it when it is complete;
  after a crash the same command renders only what is missing.
- **Keep the pieces in 10 bits** and encode the delivery once, or dark gradients break into bands. Name the colours in
  every encode, or players guess: `-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv`.
- **Judge thumbnails at 320 pixels wide.** That is how viewers meet them; YouTube covers the lower right corner with
  the length.

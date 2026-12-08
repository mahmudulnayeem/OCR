# Searchable PDF maker

Turns scanned PDFs into searchable PDFs: the pages look the same, but you can select, copy and search the text.
It runs entirely on your Mac in a browser tab. Nothing is uploaded to the internet.

## Requirements

- A Mac. The Apple engine needs Apple Silicon and a recent macOS; the Tesseract engine works on any Mac.
- [Homebrew](https://brew.sh)
- Python 3.10 or newer (`python3 --version`)

## Install

Run these in Terminal, once.

**1. Install the system tools**

```bash
brew install tesseract qpdf ghostscript unpaper pngquant
```

**2. Install the OCR software into the project folder**

```bash
cd ~/Desktop/OCR
python3 -m venv .venv
.venv/bin/pip install ocrmypdf ocrmypdf-appleocr
```

**3. Check it works**

```bash
python3 app.py demo
```

It should print `ok`.

> If you move or rename the `OCR` folder, delete `.venv` and repeat step 2. The folder's location is baked into it.

## Use

**1. Start it**

```bash
cd ~/Desktop/OCR
python3 app.py
```

**2. Open <http://127.0.0.1:8000> in your browser.**

**3. Convert**

1. Click **PDFs** and pick one or more scanned PDFs (up to 2 GB each).
2. Pick an **Engine**:
   - `apple`: Apple's built-in text recognition. Usually the faster and more accurate choice.
   - `tesseract`: the open-source engine. Use it if `apple` fails or reads a document badly.
3. Pick the **Language** the document is written in.
4. Click **Convert**.

Files are converted one at a time; the rest wait in a queue. Each row shows its progress.

**4. Get the result**

- **Download** saves the file as `<original name>_searchable.pdf`.
- **View** shows the PDF next to the text that was recognised, so you can compare them.

**5. Stop it**

Press `Ctrl+C` in the Terminal window.

> Download your files before you stop the app. Converted PDFs are kept in a temporary folder and are deleted when it stops.

## Reading the quality score

After a conversion the page shows how many recognised words are real English words, overall and per page.

| Score | Meaning |
|---|---|
| About 90% | As good as it gets. Names and rare words are not in the word list, so clean text never reaches 100%. |
| 60–75% (yellow row) | That page was read poorly. Check it by eye. |
| Under 60% (red row) | That page was read badly. Try the other engine or a better scan. |

The score is a rough guide, not a measured accuracy, and it only exists for English. Other languages show a word count only.

## Add a language

Only English is installed.

1. Download `<language>.traineddata` from [tessdata_best](https://github.com/tesseract-ocr/tessdata_best), for example `ben.traineddata` for Bengali.
2. Put the file in the `tessdata` folder.
3. Stop the app and start it again. The language now appears in the **Language** list.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Address already in use` when starting | The app is already running in another Terminal window. Use that one, or stop it with `Ctrl+C` first. |
| No `apple` in the Engine list | Step 2 of the install was skipped or `.venv` is broken. Delete `.venv` and repeat step 2. |
| Language list is empty | Tesseract is not installed. Run `brew install tesseract` and restart the app. |
| "No words were recognised" | Wrong language selected, or the scan is too faint. |
| A file shows **Failed** | The row shows the error message. Try the other engine. A password-protected PDF must be unlocked first. |
| A page was left unchanged | Pages that already contain text are skipped on purpose. |

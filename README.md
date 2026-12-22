<div align="center">

# PDFicient

**A desktop PDF toolkit with a local AI assistant. Your files stay on your computer.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/UI-PySide6-41CD52?logo=qt&logoColor=white)
![Ollama](https://img.shields.io/badge/LLM-Ollama%20(local)-000000?logo=ollama&logoColor=white)
![LangGraph](https://img.shields.io/badge/Agent-LangGraph-1C3C3C)
![Qdrant](https://img.shields.io/badge/Search-Qdrant%20(local)-DC244C)
![MCP](https://img.shields.io/badge/Excel-MCP-6E56CF)
![Tesseract](https://img.shields.io/badge/OCR-Tesseract-5C6BC0)
![Windows](https://img.shields.io/badge/Platform-Windows-0078D6)

[Features](#features) · [How it works](#how-it-works) · [Tech stack](#tech-stack) · [Setup](#setup)

</div>

---

## What it does

PDFicient handles everyday PDF work from toolbar buttons or from a chat box. You can say
*"Take pages 2 to 5 of report.pdf, rotate them right and merge them with cover.pdf"* and it
runs the tools for you. The AI models run locally through Ollama.

## Screenshots

### Main window

<p align="center">
  <img src="docs/screenshots/main-window.png" alt="Main window with the file list, page thumbnails and preview" width="850">
  <br>
  <sub>Files, page thumbnails and preview, with every tool one click away.</sub>
</p>

<br>

### Chat assistant

<p align="center">
  <img src="docs/screenshots/chat.png" alt="Chat panel showing three tool steps run from one sentence" width="850">
  <br>
  <sub>One sentence runs three tools in order, and each step is shown.</sub>
</p>

<br>

### Invoices to Excel

<p align="center">
  <img src="docs/screenshots/invoices.png" alt="Table of values read from three invoices" width="850">
  <br>
  <sub>Values are reviewed before writing: yellow needs a check, red was not found.</sub>
</p>

## Features

| Area | What you can do |
|---|---|
| **Pages** | Merge, split, extract, delete, reorder, rotate, remove blank pages |
| **Edit** | Watermark, page numbers, add text or a picture, edit title and author, compress |
| **Convert** | PDF to images, images to PDF, text to PDF, extract text |
| **Scans** | Find scanned pages, run OCR, make a searchable PDF |
| **Compare** | See added, removed and changed text between two PDFs, with page numbers |
| **Chat** | Run tools in plain English, summarize, ask questions with clickable page sources |
| **Excel** | Read fields from invoices, review them, and add them to a spreadsheet |

The app also has page previews with thumbnails, saved chat history, and dark and light themes.

## How it works

### Architecture

```mermaid
flowchart LR
    UI["Desktop app<br/>PySide6"] --> AI["AI layer<br/>agent, chat, search"]
    UI --> Tools["PDF tools"]
    AI --> Tools
    Tools --> Core["Core<br/>pypdf, OCR"]
    AI --> Ollama["Ollama<br/>local models"]
    AI --> Qdrant["Qdrant<br/>local index"]
    UI --> Excel["Excel MCP server<br/>local"]
```

### The chat agent

```mermaid
flowchart TD
    A["Your request"] --> B["Pick the tool groups needed"]
    B --> C["Choose one tool"]
    C --> D["Check its arguments"]
    D --> E["Ask you, if needed"]
    E --> F["Run the tool"]
    F -->|next step| C
    F --> G["Done"]
```

### Invoices to Excel

```mermaid
flowchart LR
    A["Invoice PDFs"] --> B["OCR if scanned"]
    B --> C["Model reads fields"]
    C --> D["Check against the PDF"]
    D --> E["You review"]
    E --> F["Back up and write"]
```

## Design choices

- **Originals are never overwritten.** Every tool makes a new file.
- **The model never sees file paths.** It refers to files by ID, and every tool call is validated with Pydantic.
- **PDF text cannot trigger actions.** The part of the AI that picks tools never reads document text.
- **You stay in control.** The app asks before removing pages or writing to Excel.
- **No guessed data.** An invoice value that is not written in the PDF is left empty.
- **Bounded agent.** A request can run at most 10 tools, with limited retries.

## Tech stack

| Part | Technology |
|---|---|
| Desktop UI | PySide6 (Qt) |
| PDF processing | pypdf, Qt PDF |
| OCR | Tesseract |
| Local models | Ollama: `qwen3.5:4b` (chat), `nomic-embed-text` (search) |
| Agent | LangGraph |
| Document search | Qdrant (local mode) |
| Excel | excel-mcp-server over MCP (stdio) |
| Validation and tests | Pydantic, pytest |

## Project structure

```text
PDFicient/
├── main.py     # starts the app
├── ui/         # windows and dialogs
├── ai/         # agent, chat, search, invoice reading
├── tools/      # one file per PDF tool
├── core/       # PDF, OCR and Excel logic
└── tests/      # automated tests
```

## Setup

You need **Windows** and **Python 3.11 or newer**.

### 1. Python packages

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```

### 2. Ollama and models (for the AI features)

Install [Ollama](https://ollama.com/download), then download the two models:

```powershell
ollama pull qwen3.5:4b
```

```powershell
ollama pull nomic-embed-text
```

The defaults suit a computer with 8 GB of RAM. Model names are set in [`ai/settings.py`](ai/settings.py).

### 3. Tesseract (for scanned PDFs)

Install it with the [Windows installer](https://github.com/UB-Mannheim/tesseract/wiki) and keep the
suggested folder. If it is installed elsewhere, set it under **Scans > Tesseract location**.

The PDF tools work without Ollama or Tesseract.

### 4. Run

```powershell
.venv\Scripts\python main.py
```

To run the tests:

```powershell
.venv\Scripts\python -m pytest
```

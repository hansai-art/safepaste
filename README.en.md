# safepaste 安心貼

**Paste confidential documents to AI, safely.**

Keep client names, tax IDs, and national ID numbers on your own machine. Send only a coded version to cloud AI, then restore the real names from the reply, locally.

<p align="center">
  <a href="https://github.com/hansai-art/safepaste/releases/latest/download/safepaste-setup.exe"><img alt="Download the Windows installer" src="https://img.shields.io/badge/Windows-Download%20installer-0078D4?style=for-the-badge&logo=data:image/svg%2Bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCIgZmlsbD0id2hpdGUiPjxwYXRoIGQ9Ik0zIDNoOHY4SDN6TTEzIDNoOHY4aC04ek0zIDEzaDh2OEgzek0xMyAxM2g4djhoLTh6Ii8%2BPC9zdmc%2B"></a>
  <a href="#macos"><img alt="macOS install" src="https://img.shields.io/badge/macOS-Install%20commands-000000?style=for-the-badge&logo=apple&logoColor=white"></a>
  <a href="#option-1-let-an-ai-install-it-for-you"><img alt="Let an AI install it" src="https://img.shields.io/badge/Ask%20an%20AI-to%20install%20it-D97757?style=for-the-badge&logo=anthropic&logoColor=white"></a>
</p>

[繁體中文](README.md) ・ [Product spec](docs/PRD.md) ・ [Threat model](docs/threat-model.md)

![Review page](docs/images/03-review.png)

---

## What it does

You want AI to analyze a client contract, but pasting the original means the data has left your company.

safepaste swaps sensitive entities for codes on your machine first:

```
Original   宏發精密工業股份有限公司的王測明經理表示，本季營收成長 12%
        ↓  processed locally, no network
Coded      公司A 的 客戶A 經理表示，本季營收成長 12%
        ↓  you paste it into ChatGPT / Claude / Gemini yourself
AI reply   建議與 公司A 重新議約，並確認 客戶A 的授權範圍
        ↓  paste back, restored locally
Result     建議與宏發精密工業股份有限公司重新議約，並確認王測明經理的授權範圍
```

The mapping table never leaves your computer.

## Four defense lines

Any single detector will miss things, so there are four layers:

| Line | What it does | Nature |
|---|---|---|
| 1. Rules + model detection | Taiwan national ID, unified business number (with statutory checksum validation), mobile, landline, email, credit card, bank account, plus an NER model for person / organization / location names | Broad coverage, will miss some |
| 2. Mapping sweep | Re-scans the replaced text for every real name and alias in the mapping; fixes residuals in place and flags them | Pure code, deterministic |
| 3. Local AI review | A local model reads the *replaced* text to find leftover sensitive strings, and plays attacker to list contextual clues that could still re-identify someone | Advisory only, never a gate |
| 4. Human confirmation | Everything is marked in the UI for item-by-item approval; export is blocked while anything is pending | Final safety valve |

**Restoration is 100% reliable**: replacement and restoration are pure deterministic code. The local model only advises; it never touches either.

**Detection is never claimed to be 100%**: research on comparable architectures ([PAPILLON](https://arxiv.org/abs/2410.17127)) reports roughly 7.5% residual leakage in the best case. That is exactly why line 4 is a human.

### Measured numbers

The model half of defense line 1, measured on 120 fictional Traditional Chinese business sentences ([golden set](benchmarks/golden_set/zh_tw_golden.jsonl)):

| Type | Precision | Recall | F1 |
|---|---|---|---|
| Person | 0.820 | 0.962 | 0.885 |
| Organization | 0.778 | 0.757 | 0.767 |
| Location | 0.810 | 1.000 | 0.895 |
| **Overall** | 0.799 | 0.860 | **0.828** |

(Default GLiNER engine; overlap counts as a hit; strict span scoring in [benchmarks/results.md](benchmarks/results.md).)

**How to read this**: organization recall is 0.757, so roughly one company name in four is missed by the model. That is not a bug report, it is why the other three lines exist. Taiwan ID numbers, phone numbers, and emails go through rules with statutory checksums and are deterministic, so they are not in this table.

About 320 ms per sentence on CPU.

### For higher coverage: add CKIP

Settings can add Academia Sinica's CKIP Chinese model, which runs **alongside** the default model and unions the results rather than replacing it. The two models fail on different categories, so the union is never worse than either alone in any category:

| Recall by type | Default GLiNER | CKIP only | Union |
|---|---|---|---|
| Person | 0.962 | 0.923 | **1.000** |
| Organization | 0.757 | 0.811 | **0.824** |
| Location | **1.000** | 0.824 | **1.000** |
| Total misses | 20 | 21 | **13** |

The cost, stated plainly: false positives go from 31 to 38 across the 120 sentences, and per-sentence time from 320 ms to 450 ms. That trade favours redaction, because a miss leaks real data while an over-match only covers a few extra characters, and defense line 4 lets a human undo over-matches.

CKIP is GPL-3.0, unlike this tool's MIT license, so it is optional, not installed by default, and the interface explains the difference and asks for confirmation before enabling it.

### The harder test: whole documents and every way a person is named

Both tables above score sentence by sentence, which flatters the tool. In a real document the same person appears first by full name, then as 林經理, then as 佳穎, and **one uncovered form is enough to expose them**.

So there is a second set: 7 complete fictional business documents ([hard set](benchmarks/hard_set/hard_documents.jsonl)) covering meeting minutes, a contract summary, a quotation, an email thread, an internal memo, a financial summary, and a complaint record, with 118 entities across 45 people and companies. It also scores per person or company, where covering every mention is required to pass:

The scoring changes too. The tables above ask whether the detector drew the right box. This one asks **the question that actually matters: after processing, is the sensitive string still there?** The pipeline runs end to end and every sensitive string is checked against the resulting text ([run_leak_benchmark.py](benchmarks/run_leak_benchmark.py)).

| Configuration | Sensitive strings not leaked | People / companies fully clean |
|---|---|---|
| Default (GLiNER) | 95.8% (113/118) | 91.1% (41/45) |
| With CKIP union | **99.2% (117/118)** | **97.8% (44/45)** |

The misses cluster in one place: title abbreviations (林經理), nicknames (佳穎), English given names (Amy), company short forms (昌隆). Full names are almost always caught. So defense line 2 derives those forms from the full names it did catch, keeps only candidates that **actually appear in this document**, and lets the mapping sweep cover them. This costs nothing in noise.

With the default engine, 5 strings survive across all 7 documents. With CKIP, 1 does: a nickname that appears exactly once, in a document that never spells out the corresponding full name. Nothing can be derived from that, so it is left to lines 3 and 4.

Defense line 3 picks up from there. It never replaces anything, it only points at suspicious strings for a human to judge, so its score is a hit rate on the residue: on the smallest model, the one only low-memory machines fall back to (phi4-mini, 2.5 GB), it **points out 3 of the 5 remaining leaks**, while also reporting 5 things that were not leaks. The two it misses are a company name that detection missed entirely and a city name. So it covers the class that is hardest to derive automatically (given name without surname, nicknames), but not all of it, which is exactly why line 4 is a human. A larger review model should do better, but this development machine has 8 GB of RAM, and unmeasured numbers do not go in this README. (To reproduce this paragraph: `python benchmarks/run_leak_benchmark.py --engines gliner --llm`, which needs Ollama. The two configurations in the table above do not.)

**If you work with real Chinese business documents, turn CKIP on.** It takes the leak rate from 4.2% to 0.8%. It is GPL-3.0, unlike this tool's MIT license, so it is not installed by default, but that gap is worth the one-time consent.

Taiwan's unified business numbers, national IDs, mobile and landline numbers, and emails go through rules with statutory checksums and leak nothing on this set. **All residual risk sits in person and company names.**

(Span-level detection accuracy is recorded separately in [hard_results.md](benchmarks/hard_results.md). Those numbers read more pessimistic than the table above, because span matching also fails a span whose text was covered but whose type label was wrong. For whether something leaks, use the table above.)

## Install

Three ways, pick one. If you are not sure, use option 1.

### Option 1: let an AI install it for you

Copy the block below and paste it to Claude Code, ChatGPT, Gemini, or any AI assistant that can operate your computer:

```text
Please install "safepaste" on this computer: https://github.com/hansai-art/safepaste

Steps:
1. First check whether I am on macOS or Windows
2. macOS: install uv (curl -LsSf https://astral.sh/uv/install.sh | sh),
   then run uv tool install git+https://github.com/hansai-art/safepaste
3. Windows: download and run the installer
   https://github.com/hansai-art/safepaste/releases/latest/download/safepaste-setup.exe
4. Once installed, start safepaste and tell me which URL to open in my browser

If you hit a PATH problem, a permissions problem, or antivirus interference, tell me
how to handle it rather than skipping it. This is a fully offline local tool and the
installation never needs an account or password from me, so if any step asks for
credentials, stop and ask me first.
```

### macOS

```bash
# 1. Install uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Install safepaste
uv tool install git+https://github.com/hansai-art/safepaste

# 3. Run (opens your browser)
safepaste
```

There is no .dmg for macOS, only the three commands above.

### Windows

**[Download safepaste-setup.exe](https://github.com/hansai-art/safepaste/releases/latest/download/safepaste-setup.exe)**, double-click it, then launch from the Start menu. No administrator rights needed, and no Python required.

Windows may show a blue "Windows protected your PC" screen the first time. That is because the installer has no purchased code-signing certificate, not because anything was detected. Click "More info", then "Run anyway". Step-by-step screens and troubleshooting are in [the Windows guide](docs/install.windows.md).

If your company blocks unsigned installers, use the command route in PowerShell instead:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv tool install git+https://github.com/hansai-art/safepaste
safepaste
```

### First launch: setup wizard

![Setup wizard](docs/images/02-wizard.png)

The wizard tells you exactly **what will be downloaded, how big, under which license, and where it goes**, and waits for your consent:

| Component | Size | License | Purpose |
|---|---|---|---|
| Ollama | ~200 MB | MIT | Runs the review model on your machine |
| Review model (recommended by RAM) | 2.5 - 7.6 GB | Apache-2.0 / MIT | Defense line 3 |
| GLiNER detection model | ~553 MB | Apache-2.0 | Name detection in defense line 1 |

You can decline the review model entirely. The tool still works, and the UI keeps reminding you that line 3 is off.

## Using it

**1. Drop a file in**

![Home](docs/images/01-home.png)

Full round-trip for `.docx`, `.xlsx`, `.txt`, `.md`. PDFs can be read in, but since PDF is a layout format that cannot be edited in place, the export is a text file.

**2. Review**

The original text with detections marked on the left, item-by-item approval on the right. Red is pending, green approved, orange is what the local AI thinks was missed, yellow is a re-identification risk note. Select text with your mouse to tag anything the detectors missed.

**3. Export and paste into any AI**

![Export](docs/images/04-export.png)

Copy the coded text and paste it wherever you like. The tool never sends anything itself: it makes no outbound requests at all, so you decide who sees it.

**4. Paste the AI's reply back to restore**

![Restore](docs/images/05-restore.png)

## Honest limits

Know these before you recommend the tool to a security team:

1. **Detection misses things, and we can tell you which kind.** On the 7-document set, after the three automatic lines, 8.9% of people and companies still have something left in the clear with the default engine, 2.2% with CKIP added. The misses cluster in nicknames, title abbreviations, and company short forms. **Review with those specifically in mind rather than checking whether full names leaked**, because full names almost never do.
2. **Context can give it away.** Replacing a name with "公司A" does not help if the text says "the world's largest foundry". Line 3 flags such clues but cannot catch them all.
3. **If the numbers themselves are the secret, renaming does not protect them.** Revenue and cost figures go out as-is.
4. **A compromised machine is out of scope.** The mapping lives in your home directory; pair this with full-disk encryption.
5. **Small review models are noisy.** On low-memory machines the wizard falls back to a smaller model, and line 3 will then flag things that are not sensitive at all: in testing, mostly document headings and field labels ("Item detail", "Complaint record"). Whole sentences, whole table rows, and anything containing an already-substituted code are filtered out in code and never shown. Treat what remains as "worth a second look", not as a to-do list.

The accurate pitch is "greatly reduces the exposure surface and shows you the residual risk", not "zero risk". This tool is built to **cut the human review workload substantially**, not to replace human review.

## Privacy and network behavior

- **Zero outbound requests** during analysis. Binds to `127.0.0.1` only.
- The only network activity is downloading model components during setup, each with explicit consent.
- The mapping table lives in `~/.safepaste/`. Never uploaded, never committed.

## Tech

Python 3.12 + FastAPI, with a dependency-free vanilla JavaScript front end (no build step; an offline tool should not drag in a package tree).

Detection combines hand-written Taiwan format rules (including the statutory checksum algorithms) with [GLiNER](https://github.com/urchade/GLiNER). Review runs on [Ollama](https://github.com/ollama/ollama). Document handling uses python-docx / openpyxl / pdfplumber / pypdfium2, all MIT or Apache licensed (AGPL PyMuPDF is deliberately avoided).

See [NOTICE.md](NOTICE.md) for attributions.

## License

MIT. Currently free for any company to use.

The CKIP Chinese model is an optional component under GPL-3.0, which differs from this project's MIT license; the UI explains this and asks for separate consent before enabling it.

---

**Author** Hans Lin (林思翰), AI director and developer, creator of AITerms.tw and key contributor to Taiwan.md. [About](https://www.techhanlin.tw/about-en/)

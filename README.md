# Vagas.com Job Scraper & Telegram Alert Bot

Automated job monitoring system for vagas.com.br with real-time Telegram alerts and AI-powered summaries using Google Gemini.

## Overview

This script continuously monitors vagas.com.br for new job postings based on custom search terms (e.g., "Desenvolvedor Python", "Product Manager", "Dados").

When a **new** job is detected:

- Extracts full details (title, company, location, salary range, benefits, full description)
- Uses **Google Gemini Flash** to generate a clean, concise summary (max 4 bullet points)
- Instantly sends a rich HTML-formatted alert to your Telegram group/channel
- Saves everything in a local SQLite database to prevent duplicates

---

## Features

- Real-time monitoring with intelligent duplicate detection
- Two smart execution modes:
  - **First run:** Initial population (saves up to 10 recent jobs per term, AI disabled)
  - **Subsequent runs:** Only brand-new jobs → Full AI analysis + instant Telegram alert
- AI summary highlighting:
  - Main responsibilities  
  - Must-have skills  
  - Key benefits  
- Beautiful Telegram alerts with HTML (bold, clickable links, bullet points)
- Multi-client support via a dedicated `clientes.db`
- Polite scraping: real browser headers, retries, random delays
- Extensive logging and automatic recovery on failures

---

## Requirements

- Python 3.8+
- requests  
- beautifulsoup4  
- google-generativeai  

Install dependencies:

```bash
pip install requests beautifulsoup4 google-generativeai
```

---

## Database Setup

### vagasVagas.db  
Created automatically.  
Stores all scraped jobs and prevents duplicates.

### clientes.db  
You must create this one manually:

```sql
CREATE TABLE cliente (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    role TEXT NOT NULL
);

-- Example inserts
INSERT INTO cliente (name, role) VALUES ('Cliente A', 'Desenvolvedor Backend');
INSERT INTO cliente (name, role) VALUES ('Cliente B', 'Engenheiro de Dados');
```

---

## Configuration 

```python
# Telegram
TELEGRAM_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"
TELEGRAM_CHAT_ID = "-YOUR_TELEGRAM_CHAT_ID"

# Google Gemini API
API_KEY = "YOUR_GEMINI_API_KEY"

# Scraper settings
TEMPO_ESPERA = 300         # Seconds between cycles
VAGAS_POR_PAGINA = 10      # Max jobs saved per term on first run
```

---

## How It Works

### 1. **First Execution**
- For each search term:
  - Scrapes up to 10 recent vacancies
  - Saves everything in the database
  - Does **not** send alerts
  - Does **not** use AI

### 2. **Continuous Monitoring**
Runs every X seconds:

1. Fetch page 1  
2. If the job is already in the database → stop searching further (efficient)  
3. If it is **new**:
   - Scrape full details  
   - Send the job description to **Google Gemini**  
   - Generate a clean summary with **max 4 bullet points**  
   - Send formatted Telegram alert  
   - Save to database  

Infinite loop, safely handles errors and retries.

---

## Example Telegram Alert

```
🚨 ALERTA: NOVA VAGA ENCONTRADA (VAGAS.COM)! 🚨
Busca: Desenvolvedor Python
Vaga: Desenvolvedor Python Pleno
Empresa: TechFlow Solutions
Localização: 100% Home Office

Resumo:
• Desenvolvimento de APIs e microsserviços em Python/FastAPI

• Experiência com Docker, AWS e PostgreSQL (obrigatório)

• Benefícios: Vale alimentação, plano de saúde premium, horário flexível

• Faixa salarial: R$ 10.000 - R$ 14.000
```

---

## Running

```bash
python vagas.py
```


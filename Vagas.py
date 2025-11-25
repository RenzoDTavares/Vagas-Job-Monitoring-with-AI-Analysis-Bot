import requests
from bs4 import BeautifulSoup
import time
import logging
import re 
import google.genai as genai 
from google.genai import Client
import sqlite3
from datetime import datetime
from urllib.parse import urlencode 
import html 

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

DB_VAGAS_NOME = "vagasVagas.db"
TEMPO_ESPERA = 10 
VAGAS_POR_PAGINA = 10 

TELEGRAM_TOKEN = "YOUR_TOKEN"
TELEGRAM_CHAT_ID = "YOUR_CHAT_ID"

URL_BASE = 'https://www.vagas.com.br/vagas-de-'

MAX_RETRIES = 3 
RETRY_DELAY = 2 

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36',
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Connection': 'keep-alive',
    'Upgrade-Insecure-Requests': '1'
}

def send_telegram_message(message):
    """Envia uma mensagem formatada para o Telegram (HTML)."""
    print("\n===== DEBUG MESSAGE SEND =====")
    print(message)
    print("===== END DEBUG =====\n")

    if not message:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    
    payload = {
        'chat_id': TELEGRAM_CHAT_ID,
        'text': message,
        'parse_mode': 'HTML', 
        'disable_web_page_preview': True
    }
    try:
        response = requests.post(url, data=payload)
        response.raise_for_status()
        logging.info(" [TELEGRAM] Mensagem enviada com sucesso!")
    except requests.exceptions.RequestException as e:
        if e.response is not None:
            logging.error(f"❌ [TELEGRAM] Erro ao enviar mensagem: {e}")
            logging.error(f"📌 [TELEGRAM RESPONSE] {e.response.text}")
        else:
            logging.error(f"❌ [TELEGRAM] Erro ao enviar mensagem (sem resposta): {e}")


API_KEY = "YOUR_GOOGLE_API_KEY" 
client = Client(api_key=API_KEY) 

prompt_sistema = (
    "Você é um assistente de recrutamento. Sua tarefa é analisar a descrição de uma vaga de emprego "
    "e fornecer um resumo conciso e de alta qualidade (máximo 4 tópicos). "
    "O resumo deve destacar as responsabilidades principais, os requisitos obrigatórios (hard skills) "
    "e os benefícios/diferenciais que o candidato deve saber antes de se candidatar. "
    
    "A saída deve ser texto simples (RAW TEXT). Não use caracteres de formatação Markdown como * (asterisco), ** (negrito) ou # (cabeçalho). CADA TÓPICO DEVE SER SEPARADO POR DUAS QUEBRAS DE LINHA (\n\n)."
)

def analisa_vaga_com_ia(client, descricao_completa):
    """Usa o Gemini para resumir a descrição da vaga com até 3 tentativas (Retry)."""
    
    if not descricao_completa or descricao_completa == 'Descrição não fornecida.':
        return "[Análise Gemini - Descrição não disponível para análise.]"
        
    MAX_RETRIES = 3
    for attempt in range(MAX_RETRIES):
        try:
            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=[prompt_sistema, descricao_completa],
            )
            return "\n" + response.text.strip()
            
        except Exception as e:
            error_message = str(e)
            logging.error(f" [IA ERROR]: Falha na tentativa {attempt + 1}. Erro: {error_message}")

            if attempt == MAX_RETRIES - 1:
                return f"\n[Análise Gemini - FALHA CRÍTICA após {MAX_RETRIES} tentativas. Erro: {error_message}]"
            
            sleep_time = 2 ** attempt
            logging.info(f" [IA RETRY]: Modelo sobrecarregado. Aguardando {sleep_time}s antes de tentar novamente...")
            time.sleep(sleep_time)

    return "\n[Análise Gemini - FALHA INESPERADA. Verifique a chave ou o serviço.]"

def inicializa_db_vagas():
    """Cria a tabela de vagas com a chave composta (vagas_id + busca_termo)."""
    con = sqlite3.connect(DB_VAGAS_NOME)
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS vagas_encontradas (
            vagas_id TEXT NOT NULL, 
            busca_termo TEXT NOT NULL,
            titulo TEXT NOT NULL,
            empresa TEXT,
            meio_contratacao TEXT,
            restricao_candidatura TEXT,
            regime_contratacao TEXT,
            url_vaga TEXT,
            resumo_ia TEXT,
            data_extracao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (vagas_id, busca_termo)
        )
    """)
    con.commit()
    con.close()
    logging.info(f" [DB] Banco de dados '{DB_VAGAS_NOME}' inicializado.")

def verifica_vaga_existe(vagas_id, busca_termo):
    """Verifica se a vaga já existe no DB para o termo de busca específico."""
    con = sqlite3.connect(DB_VAGAS_NOME)
    cur = con.cursor()
    cur.execute("SELECT 1 FROM vagas_encontradas WHERE vagas_id = ? AND busca_termo = ?", (vagas_id, busca_termo))
    existe = cur.fetchone() is not None
    con.close()
    return existe

def has_data_for_term(search_term):
    """Checa se já há dados salvos para um termo de busca específico."""
    con = sqlite3.connect(DB_VAGAS_NOME)
    cur = con.cursor()
    cur.execute("SELECT COUNT(*) FROM vagas_encontradas WHERE busca_termo = ?", (search_term,))
    count = cur.fetchone()[0]
    con.close()
    return count > 0

def salva_vaga_no_db(dados):
    """Salva a vaga no DB."""
    con = sqlite3.connect(DB_VAGAS_NOME)
    cur = con.cursor()
    try:
        cur.execute("""
            INSERT OR REPLACE INTO vagas_encontradas (
                vagas_id, busca_termo, titulo, empresa, meio_contratacao, 
                restricao_candidatura, regime_contratacao, url_vaga, resumo_ia
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, dados)
        con.commit()
        logging.info(f" [DB] Vaga {dados[0]} ('{dados[2]}') salva/atualizada.")
    except sqlite3.Error as e:
        logging.error(f" [DB] Erro ao salvar vaga: {e}")
    finally:
        con.close()

def fetch_clients():
    """Simula a leitura de termos de busca da tabela cliente (clients.db)."""
    try:
        con = sqlite3.connect("clientes.db")
        cur = con.cursor()
        cur.execute("SELECT id, name, role FROM cliente") 
        clients = cur.fetchall()
        con.close()
        return clients
    except sqlite3.Error as e:
        logging.error(f"Erro ao acessar clients.db: {e}. Usando termo de busca padrão 'Desenvolvedor'.")
        return [(1, "Cliente Padrão", "Desenvolvedor")] 
    except Exception as e:
        logging.error(f"Erro inesperado ao buscar clientes: {e}. Usando termo de busca padrão.")
        return [(1, "Cliente Padrão", "Desenvolvedor")]

def extract_vagas_id(link):
    match = re.search(r'/vagas/(v\d+)/', link)
    if match:
        return match.group(1).strip()
    return 'N/A'

def clean_title_and_extract_id(full_title):
    match = re.match(r'(\d{4,6}\s*-\s*)?(.*)', full_title, re.IGNORECASE)
    internal_company_id = 'N/A'
    cleaned_title = full_title
    
    if match and match.group(1):
        internal_company_id = match.group(1).replace('-', '').strip()
        cleaned_title = match.group(2).strip()
    
    return cleaned_title, internal_company_id

def split_contract_medium(full_value):
    restriction_keywords = [
        'A empresa aceita candidaturas de', 
        'A empresa aceita apenas candidaturas de'
    ]
    
    for keyword in restriction_keywords:
        if keyword in full_value:
            parts = full_value.split(keyword, 1)
            location = parts[0].strip()
            restriction = keyword + parts[1].strip()
            return location, restriction
    
    return full_value.strip(), 'N/A'

def extract_vaga_links(html_content):
    soup = BeautifulSoup(html_content, 'html.parser')
    vagas_div = soup.find('div', id='todasVagas')
    if not vagas_div:
        return []
    
    links = []
    for li in vagas_div.find_all('li', class_='vaga'):
        cargo = li.find('h2', class_='cargo')
        if cargo and cargo.a:
            link = 'https://www.vagas.com.br' + cargo.a['href']
            links.append(link)
    return links

def extract_vaga_details(html_content):
    soup = BeautifulSoup(html_content, 'html.parser')
    details = {}

    short_desc = soup.find('div', class_='job-shortdescription__column job-shortdescription__column--second')
    if short_desc:
        full_title = short_desc.find('h1', class_='job-shortdescription__title').get_text(strip=True) if short_desc.find('h1', class_='job-shortdescription__title') else 'N/A'
        
        details['titulo'], details['id_interno'] = clean_title_and_extract_id(full_title)
        details['empresa'] = short_desc.find('h2', class_='job-shortdescription__company').get_text(strip=True) if short_desc.find('h2', class_='job-shortdescription__company') else 'N/A'
        nivel = short_desc.find('span', class_='job-hierarchylist__item--level')
        details['nivel'] = nivel.find('span').get_text(strip=True) if nivel and nivel.find('span') else 'N/A'
    else:
        details['titulo'] = details['empresa'] = details['nivel'] = details['id_interno'] = 'N/A'

    info_list = soup.find('ul', class_='clearfix')
    details['faixa_salarial'] = details['meio_contratacao'] = details['regime_contratacao'] = 'N/A'
    details['restricao_candidatura'] = 'N/A'
    
    if info_list:
        for li in info_list.find_all('li'):
            label = li.find('span')
            value = li.find_all('span')[-1].get_text(strip=True)
            label_text = label.get_text(strip=True) if label else ''
            
            if 'Faixa salarial' in label_text:
                details['faixa_salarial'] = value
            elif 'info-localizacao' in li.find('span')['class']:
                details['meio_contratacao'], details['restricao_candidatura'] = split_contract_medium(value)
            elif 'info-modelo-contratual' in li.find('span')['class']:
                details['regime_contratacao'] = value

    benefits_list = soup.find('ul', class_='job-benefits__list')
    if benefits_list:
        details['beneficios'] = [item.find('span', class_='benefit-label').get_text(strip=True) for item in benefits_list.find_all('li', class_='job-benefits__list-item') if item.find('span', class_='benefit-label')]
    else:
        details['beneficios'] = []

    description_div = soup.find('div', class_='job-tab-content job-description__text texto', attrs={'data-testid': 'JobDescription'})
    if description_div:
        details['descricao_completa'] = description_div.get_text(separator=' ', strip=True)
    else:
        details['descricao_completa'] = 'Descrição não fornecida.'

    return details

def fetch_page(url, session, retries=MAX_RETRIES):
    for attempt in range(retries):
        try:
            response = session.get(url, timeout=15, allow_redirects=True)
            if response.status_code == 200:
                return response.text
            else:
                logging.error(f"Falha ao acessar {url}: Status {response.status_code}")
        except requests.RequestException as e:
            logging.error(f"Erro na tentativa {attempt + 1} para {url}: {str(e)}")
        time.sleep(RETRY_DELAY)
    return None

def run_scraper_cycle(search_term):
    """Executa um ciclo completo de extração, salvamento e análise condicional com paginação."""
    session = requests.Session()
    session.headers.update(HEADERS)
    vagas_processadas_count = 0
    page_num = 1 
    
    is_first_run = not has_data_for_term(search_term)
    modo_execucao = "População Inicial (IA Off)" if is_first_run else "Monitoramento Contínuo (Até Duplicação - IA On para Novas)"
    
    logging.info(f"[Modo] {modo_execucao} para o termo: {search_term}")
    
    try:
        while True:
            params = {
                'q': search_term,
                'm[]': ['100% Home Office', 'Empresa e Home Office'],
                'pagina': page_num
            }
            
            logging.info(f" Consultando página {page_num}...")
            
            response = session.get(URL_BASE, params=params, timeout=15, allow_redirects=True)
            
            if response.status_code != 200:
                logging.error(f"Falha ao acessar a página {page_num} do Vagas.com. Status {response.status_code}. Fim da Paginação.")
                break 
            
            html_content = response.text

            vaga_links = extract_vaga_links(html_content)
            logging.info(f"Encontrados {len(vaga_links)} links de vagas na página {page_num}.")

            if not vaga_links:
                logging.info(f"Fim da Paginação. Nenhuma vaga encontrada na página {page_num} para '{search_term}'.")
                break 

            for link in vaga_links:
                vagas_id = extract_vagas_id(link)
                
                if vagas_id == 'N/A':
                    logging.error(f"Não foi possível extrair o ID da vaga para o link: {link}")
                    continue

                if not is_first_run and verifica_vaga_existe(vagas_id, search_term):
                    logging.info(f"⛔ Vaga ID {vagas_id} já existe no DB para '{search_term}'. Parada imediata na página {page_num}.")
                    return 

                html_vaga = fetch_page(link, session)
                if not html_vaga:
                    logging.warning(f"Falha ao acessar detalhes da vaga: {link}")
                    continue

                details = extract_vaga_details(html_vaga)
                
                if is_first_run:
                    resumo_ia = "[Análise de IA ignorada no modo População Inicial]"
                    logging.info(f" [VAGA NOVA] ID: {vagas_id}. IA: OFF. Salvando no DB.")
                else:
                    logging.info(f" [VAGA NOVA] ID: {vagas_id}. IA: ON. Enviando para análise...")
                    resumo_ia = analisa_vaga_com_ia(client, details['descricao_completa'])
                    
                    resumo_limpo = re.sub(r'```.*?```', '', resumo_ia, flags=re.DOTALL)

                    resumo_limpo = re.sub(r'\bimport\s+\w+', '', resumo_limpo)

                    resumo_limpo = re.sub(r'Aqui está o resumo conciso[\s\S]*?\n\n', '', resumo_limpo, 1)

                    final_resumo_formatado = resumo_limpo.strip()

                    final_resumo_formatado = final_resumo_formatado.replace("<br>", "\n")

                    linhas = [linha.strip() for linha in final_resumo_formatado.split("\n") if linha.strip()]
                    linhas = [f"• {linha}" if not linha.startswith("•") else linha for linha in linhas]

                    final_resumo_formatado = "\n".join(linhas)

                    escaped_search_term = html.escape(search_term)
                    escaped_titulo = html.escape(details['titulo'])
                    escaped_empresa = html.escape(details['empresa'])
                    escaped_meio_contratacao = html.escape(details['meio_contratacao'])
                    
                    escaped_link = link.replace('"', '%22').replace("'", "%27")

                    message = (
                f"<b>🚨 ALERTA: NOVA VAGA ENCONTRADA (VAGAS.COM)! 🚨</b>\n"
                f"<b>Busca:</b> {escaped_search_term}\n"
                f"<b>Vaga:</b> <a href=\"{escaped_link}\">{escaped_titulo}</a>\n"
                f"<b>Empresa:</b> {escaped_empresa}\n"
                f"<b>Localização:</b> {escaped_meio_contratacao}\n\n"
                f"<b>Resumo:</b>\n{final_resumo_formatado}"
            )

                    send_telegram_message(message) 

                    logging.info(f"\n🚨🚨 NOVA VAGA ENCONTRADA: {details['titulo'].strip()} 🚨🚨")
                    logging.info(f"| Link: {link.strip()}")
                    logging.info(f"| Meio de Contratação: {details['meio_contratacao'].strip()}")
                    logging.info(f"| --- RESUMO DA IA ---")
                    logging.info(resumo_ia.strip())
                    logging.info(f"--------------------------------------------------")
                    
                registro_db = (
                    vagas_id,
                    search_term, 
                    details['titulo'].strip(),
                    details['empresa'].strip(),
                    details['meio_contratacao'].strip(),
                    details['restricao_candidatura'].strip(),
                    details['regime_contratacao'].strip(),
                    link.strip(),
                    resumo_ia
                )
                salva_vaga_no_db(registro_db)
                vagas_processadas_count += 1
                
                if is_first_run and vagas_processadas_count >= VAGAS_POR_PAGINA:
                    logging.info(f"✅ População Inicial concluída para '{search_term}'. {vagas_processadas_count} vagas salvas.")
                    return 

            page_num += 1
            time.sleep(RETRY_DELAY) 
        
        if not is_first_run and vagas_processadas_count > 0:
            logging.info(f"✅ Ciclo de monitoramento concluído para '{search_term}'. {vagas_processadas_count} novas vagas processadas.")
        elif vagas_processadas_count == 0:
            logging.info(f"Nenhuma nova vaga encontrada neste ciclo para '{search_term}'.")

    except Exception as e:
        logging.error(f"Erro geral no ciclo de extração para '{search_term}': {str(e)}")

    finally:
        session.close()

if __name__ == "__main__":
    inicializa_db_vagas() 
    
    while True:
        try:
            logging.info(f"\n##################################################") 
            logging.info(f"## INICIANDO NOVO CICLO DE MONITORAMENTO DE CLIENTES ##") 
            logging.info(f"##################################################") 
            
            clients = fetch_clients()
            
            for client_id, client_name, search_term in clients:
                logging.info(f"\n[CLIENTE ID: {client_id} / Nome: {client_name}] Buscando por: **{search_term}**")
                run_scraper_cycle(search_term) 
                time.sleep(RETRY_DELAY)
            
            logging.info(f"\n💤 Todos os clientes processados. Sistema em espera por {TEMPO_ESPERA} segundos...") 
            time.sleep(TEMPO_ESPERA)
            
        except KeyboardInterrupt:
            logging.info("Execução interrompida pelo usuário.")
            break
        except Exception as e:
            logging.critical(f"Falha crítica no loop principal: {e}. Reiniciando em {TEMPO_ESPERA} segundos.")
            time.sleep(TEMPO_ESPERA)
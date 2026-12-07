import io
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import cloudinary
import cloudinary.uploader
import mysql.connector
import pandas as pd
import requests

EXCEL = '/media/rafael/KINGSTON/Projetos/Produtos.xlsx'
LIMITE = int(sys.argv[1]) if len(sys.argv) > 1 else None
H = {'User-Agent': 'Mozilla/5.0'}

cloudinary.config(
    cloud_name='zdg4jn9j',
    api_key=os.environ['CLOUDINARY_API_KEY'],
    api_secret=os.environ['CLOUDINARY_API_SECRET'],
)

conn = mysql.connector.connect(
    host='localhost',
    user='root',
    password=os.environ['DB_PASSWORD'],
    database='FormaFantasiaDB',
)
cursor = conn.cursor()


def norm(v):
    return '' if pd.isna(v) else str(v).strip()


def chave_url(url):
    return '/'.join(url.split('/')[3:])


def processar(tarefa):
    produto_id, capa_cloud, links, link_capa = tarefa
    resultado = []
    for link in links:
        if capa_cloud and link_capa and chave_url(link) == chave_url(link_capa):
            resultado.append((capa_cloud, 1))
            continue
        try:
            r = requests.get(link, headers=H, timeout=20)
            if r.status_code != 200:
                print(f'  nao encontrada ({r.status_code}): {link}')
                continue
            up = cloudinary.uploader.upload(io.BytesIO(r.content), folder='formafantasia/produtos')
            resultado.append((up['secure_url'], 0))
        except Exception as e:
            print(f'  erro em {link}: {e}')
    if resultado and not any(p for _, p in resultado):
        if capa_cloud:
            resultado.insert(0, (capa_cloud, 1))
        else:
            resultado[0] = (resultado[0][0], 1)
    return produto_id, resultado


df = pd.read_excel(EXCEL)

cursor.execute('SELECT Id, Nome, Referencia, FotoUrl FROM Produtos ORDER BY Id')
por_chave = {}
for pid, nome, ref, foto in cursor.fetchall():
    por_chave.setdefault((norm(nome), norm(ref)), []).append((pid, foto or ''))

cursor.execute('SELECT DISTINCT ProdutoId FROM FotosProduto')
ja_feitos = {r[0] for r in cursor.fetchall()}

vistos = {}
tarefas = []
sem_par = 0
for _, row in df.iterrows():
    if pd.isna(row['Preço do produto (imposto incl.)']):
        continue
    chave = (norm(row['Nome do Produto (Português (Portuguese))']), norm(row['Referência do produto']))
    i = vistos.get(chave, 0)
    vistos[chave] = i + 1
    candidatos = por_chave.get(chave, [])
    if i >= len(candidatos):
        sem_par += 1
        continue
    produto_id, capa_cloud = candidatos[i]
    if produto_id in ja_feitos:
        continue
    links = list(dict.fromkeys(re.findall(r'https?://[^\s,]+', norm(row['Todos os links de imagem do produto']))))
    if not links:
        continue
    link_capa = norm(row['Link da imagem da capa do produto'])
    tarefas.append((produto_id, capa_cloud, links, link_capa))

if LIMITE:
    tarefas = tarefas[:LIMITE]

capas = {t[0]: t[1] for t in tarefas}
print(f'{len(tarefas)} produtos para processar ({sem_par} linhas do Excel sem produto na BD)')

feitos = 0
with ThreadPoolExecutor(max_workers=8) as ex:
    futuros = [ex.submit(processar, t) for t in tarefas]
    for f in as_completed(futuros):
        produto_id, fotos = f.result()
        if not fotos:
            continue
        for url, principal in fotos:
            cursor.execute(
                'INSERT INTO FotosProduto (CaminhoFicheiro, Principal, ProdutoId) VALUES (%s, %s, %s)',
                (url, principal, produto_id),
            )
            if principal and not capas[produto_id]:
                cursor.execute('UPDATE Produtos SET FotoUrl = %s WHERE Id = %s', (url, produto_id))
        conn.commit()
        feitos += 1
        if feitos % 100 == 0:
            print(f'{feitos}/{len(tarefas)}')

print(f'Concluido: {feitos} produtos com fotos.')
conn.close()
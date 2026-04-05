# Projeto de Detecção de Anomalias em Logs de Acesso (SRE & Data Science)

Este projeto simula um ambiente de monitoramento de Site Reliability Engineering (SRE), utilizando o algoritmo de Machine Learning **Isolation Forest** para identificar anomalias em logs de acesso de servidores web.

## 🚀 Funcionalidades

- **Geração de Dados Sintéticos**: Simula logs reais com comportamentos normais e anômalos.
- **Detecção Inteligente**: Utiliza `Isolation Forest` para identificar padrões suspeitos sem necessidade de treinamento supervisionado.
- **Relatório Automatizado**: Gera um resumo textual das anomalias encontradas (IPs, horários e tipos de erro).
- **Dashboard Interativo**: Visualização em tempo real com **Streamlit**, destacando em vermelho as linhas de log anômalas.

## 📂 Estrutura do Projeto

- `log_gen.py`: Script para gerar o arquivo `access.log`.
- `detector.py`: Processa os logs e aplica o modelo de detecção.
- `reporter.py`: Gera um relatório de texto no terminal.
- `dashboard.py`: Interface web para visualização dos dados.
- `requirements.txt`: Dependências do projeto.

## 🛠️ Instalação e Execução

### Passo 1: Instalar as Dependências e preparar o ambiente
Recomenda-se o uso de um ambiente virtual (venv):
```bash
python -m venv .venv
.\venv\Scripts\activate   # Windows
pip install -r requirements.txt
```

### Passo 2: Executar o script para gerar logs de acesso simulados
```bash
python log_gen.py
```

### Passo 3: Executar o detector
```bash
python detector.py
```

### (Opcional) Passo 4. Ver relatório e dashboard
```bash
python reporter.py
```

### Passo 5: Executar o dashboard GUI
```bash
streamlit run dashboard.py
```

## 📊 Notas sobre o projeto:

Feito usando geração de codigo por agentes de IA dentro do OpenCode CLI. Testando o acrescimo a pipeline junto com o VS code "o IDE padrão que eu uso".

O codigo gerado foi analisado e modificado por mim. Nesse projeto, a geração do log_gen.py não levou a ganhos significativos de tempos, no entanto, pelo menos para um codigo simples como esse, o agente gerou um codigo sem falhas e que, tirando um unico erro "o script salvava o codigo em .txt", funcionou desde a primeira vez.

Sobre a funcionalidade do gerador:

O gerador insere três tipos principais de comportamento suspeito:
- **Status 403 repentino**: Tentativas de acesso a áreas restritas (IPs de rede externa).
- **Alta Latência**: Respostas do servidor levando cerca de 10 segundos.
- **Picos de Acesso (IP Spike)**: Muitos acessos originados de um único IP em curto intervalo.

---
*Projeto desenvolvido para fins educacionais integrando práticas de SRE e Ciência de Dados.*

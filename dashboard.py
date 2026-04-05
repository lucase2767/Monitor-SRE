import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import os

# Estilo e layout
st.set_page_config(page_title="SRE Anomaly Monitor", layout="wide", page_icon="🛡️")

def highlight_anomalies(row):
    if row['is_anomaly'] == 1:
        return ['background-color: rgba(255, 76, 76, 0.2)'] * len(row)
    return [''] * len(row)

def load_data():
    """Load data with fallback for cloud deployment."""
    # Try detected data first, fall back to raw log
    if os.path.exists('access_detected.csv'):
        df = pd.read_csv('access_detected.csv')
    elif os.path.exists('access.log'):
        st.warning("⚠️ Running on raw logs. Run `detector.py` locally for anomaly detection.")
        df = pd.read_csv('access.log')
        df['is_anomaly'] = 0  # Default: no anomalies detected
    else:
        return None
    
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df

def main():
    """Interface Streamlit para monitoramento de logs."""
    st.sidebar.title("Filtros de Investigação")

    df = load_data()
    if df is None:
        st.error("🚨 No data files found! Please run `log_gen.py` and `detector.py` locally first.")
        st.info("💡 For Streamlit Cloud: Commit `access.log` and `access_detected.csv` to your GitHub repository.")
        st.stop()

    # Filtro de IP
    ips = ["Todos"] + list(df['ip'].unique())
    selected_ip = st.sidebar.selectbox("Filtrar por endereço IP:", ips)
    
    # Filtro de Apenas Anomalias
    show_only_anomalies = st.sidebar.checkbox("Exibir apenas incidentes suspeitos", value=False)

    # Aplicação dos filtros
    display_df = df.copy()
    if selected_ip != "Todos":
        display_df = display_df[display_df['ip'] == selected_ip]
    if show_only_anomalies:
        display_df = display_df[display_df['is_anomaly'] == 1]

    # Resto do layout (cabeçalho, métricas, gráficos e tabela)
    st.title("🛡️ Painel de Observabilidade & Segurança")
    st.markdown(f"""
    **Status do Sistema:** {'Incidentes Detectados' if df['is_anomaly'].sum() > 0 else 'Normal'}  
    Bem-vindo ao centro de comando. Abaixo estão as análises comportamentais baseadas em tráfego de rede.
    """)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total de Requisições", len(df))
    m2.metric("Incidentes Isolados", df['is_anomaly'].sum(), delta_color="inverse")
    m3.metric("Taxa de Erro (403)", len(df[df['status'] == 403]))
    m4.metric("Latência Média", f"{df['latency'].mean():.2f}ms")

    st.divider()

    col_chart1, col_chart2 = st.columns(2)
    
    with col_chart1:
        st.subheader("Mapa de Calor: Latência vs Tamanho")
        fig = px.scatter(df, x="latency", y="size", color="is_anomaly", 
                         color_discrete_map={0: "#00CC96", 1: "#EF553B"},
                         hover_data=['ip', 'status'],
                         labels={"is_anomaly": "É Anomalia?"})
        st.plotly_chart(fig, use_container_width=True)

    with col_chart2:
        st.subheader("🌍 Origem do Tráfego Suspeito")
        anomaly_ips = df[df['is_anomaly'] == 1]['ip'].value_counts().reset_index()
        fig_bar = px.bar(anomaly_ips, x='ip', y='count', 
                         labels={'ip': 'Endereço IP', 'count': 'Total de Anomalias'},
                         color_discrete_sequence=['#EF553B'])
        st.plotly_chart(fig_bar, use_container_width=True)

    st.subheader("Registro de Eventos Recentes")
    st.caption("As linhas sombreadas em vermelho indicam comportamento que foge ao padrão estatístico aprendido pelo modelo.")
    st.dataframe(
        display_df.tail(100).style.apply(highlight_anomalies, axis=1),
        use_container_width=True,
        height=400
    )

    with st.expander("💡 O que este painel me diz?"):
        st.write("""
            Este painel não olha apenas para erros 403. O modelo de **Isolation Forest** analisa a correlação entre:
            - **Frequência**: O IP está batendo muito mais que o normal?
            - **Latência**: A resposta está demorando por causa de um processamento pesado ou ataque de DoS?
            - **Payload**: O tamanho dos dados enviados/recebidos faz sentido para essa rota?
            
            Se um IP tem latência alta E frequência alta, mesmo com status 200, o modelo pode marcá-lo como anomalia.
        """)

if __name__ == "__main__":
    main()

import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
import numpy as np

def detect_anomalies(file_path='access.log'):
    """Processa logs e identifica anomalias."""
    print("Iniciando motor de análise comportamental...")

    try:
        df = pd.read_csv(file_path)
    except FileNotFoundError:
        print(f"❌ Erro: Arquivo '{file_path}' não encontrado.")
        return

    df['timestamp'] = pd.to_datetime(df['timestamp'])

    ip_activity = df['ip'].value_counts().to_dict()
    df['requests_per_ip'] = df['ip'].map(ip_activity)

    X = df[['status', 'latency', 'size', 'requests_per_ip']].copy()

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    model = IsolationForest(
        n_estimators=150, 
        contamination=0.05, 
        random_state=42
    )

    print("Calculando scores de anomalia...")
    df['is_anomaly'] = model.fit_predict(X_scaled)
    df['is_anomaly'] = df['is_anomaly'].apply(lambda x: 1 if x == -1 else 0)

    # 5. Salvar
    df.to_csv('access_detected.csv', index=False)

    print(f"Concluído: {df['is_anomaly'].sum()} incidentes isolados.")


if __name__ == "__main__":
    detect_anomalies()

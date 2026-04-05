import pandas as pd
import numpy as np
import random
from datetime import datetime, timedelta

def generate_logs(n=1000, anomaly_ratio=0.05):
    """
    Gera um arquivo access.log sintético com anomalias.
    
    Normal: Status 200, Latência baixa, IPs variados.
    Anomalias: Status 403 repentino, Latência de ~10s, Picos de acesso de um mesmo IP.
    """
    print(f"Gerando {n} logs com {anomaly_ratio*100}% de anomalias...")
    
    logs = []
    base_time = datetime.now()
    
    n_anomalies = int(n * anomaly_ratio)
    n_normal = n - n_anomalies
    
    # Gerar logs normais
    for i in range(n_normal):
        timestamp = base_time - timedelta(seconds=i)
        ip = f"192.168.1.{random.randint(1, 100)}"
        status = 200
        latency = random.randint(10, 200) # ms
        size = random.randint(500, 5000)
        logs.append([timestamp, ip, status, latency, size])
        
    # Gerar anomalias
    for i in range(n_anomalies):
        timestamp = base_time - timedelta(seconds=random.randint(0, n))
        
        anomaly_type = random.choice(['403', 'high_latency', 'ip_spike'])
        
        if anomaly_type == '403':
            ip = f"10.0.0.{random.randint(1, 5)}"
            status = 403
            latency = random.randint(5, 50)
            size = random.randint(100, 300)
        elif anomaly_type == 'high_latency':
            ip = f"192.168.1.{random.randint(1, 100)}"
            status = 200
            latency = random.randint(9000, 11000) # ~10s
            size = random.randint(2000, 8000)
        else: # ip_spike
            ip = "8.8.8.8"
            status = 200
            latency = random.randint(50, 150)
            size = random.randint(500, 1500)
            
        logs.append([timestamp, ip, status, latency, size])

    # Modificação de .txt para .csv para facilitar a leitura e análise
    df = pd.DataFrame(logs, columns=['timestamp', 'ip', 'status', 'latency', 'size'])
    df = df.sort_values('timestamp')
    df.to_csv('access.log', index=False)
    print("Arquivo 'access.log' gerado com sucesso.")

if __name__ == "__main__":
    generate_logs()

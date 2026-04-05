import pandas as pd

def generate_report(file_path='access_detected.csv'):
    """Exibe um resumo das anomalias detectadas no terminal."""
    try:
        df = pd.read_csv(file_path)
    except FileNotFoundError:
        print(f"Erro: Arquivo '{file_path}' não encontrado. Execute o 'detector.py' primeiro.")
        return

    anomalies = df[df['is_anomaly'] == 1]
    
    print("\n" + "="*50)
    print("RELATÓRIO DE DETECÇÃO DE ANOMALIAS")
    print("="*50)
    print(f"Total de logs analisados: {len(df)}")
    print(f"Total de anomalias detectadas: {len(anomalies)}")
    print(f"Porcentagem de anomalias: {len(anomalies)/len(df)*100:.2f}%")
    print("-" * 50)
    
    if not anomalies.empty:
        print("\nIPs e Horários Suspeitos:")
        # Mostrar os primeiros 20 (para não lotar o terminal)
        print(anomalies[['timestamp', 'ip', 'status', 'latency']].head(20).to_string(index=False))
        
        print("\nPrincipais IPs causadores de anomalias:")
        print(anomalies['ip'].value_counts().head(5))
        
        print("\nDistribuição de Status nas Anomalias:")
        print(anomalies['status'].value_counts())
    else:
        print("Nenhuma anomalia encontrada.")
    
    print("="*50 + "\n")

if __name__ == "__main__":
    generate_report()

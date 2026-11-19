import pandas as pd
import openpyxl


def importação_de_dados(nome_arquivo: str):
    """
    Função para importar dados de um arquivo Excel.
    
    Parâmetros:
    nome_arquivo (str): O caminho para o arquivo Excel a ser importado.
    
    Retorna:
    pd.DataFrame: Um DataFrame contendo os dados do arquivo Excel.
    """
    try:
        df = pd.read_excel(f'input/{nome_arquivo}', engine='openpyxl')
        return df
    except Exception as e:
        print(f"Erro ao importar o arquivo {nome_arquivo}: {e}")
        return None


if __name__ == "__main__":
    # Teste da função de importação de dados
    nome_arquivo_teste = "exemplo.xlsx"  # Substitua pelo nome do seu arquivo de teste
    df_teste = importação_de_dados(nome_arquivo_teste)
    
    if df_teste is not None:
        print("Dados importados com sucesso:")
        print(df_teste.head())
    else:
        print("Falha na importação dos dados.")

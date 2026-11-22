# Spark Money · Spark Challenge

Spark Money categorizza da sola le spese di un conto corrente e calcola i numeri della
dashboard: saldo disponibile, spese fisse, budget, risparmio.

| Cartella / file | Cosa c'è |
|---|---|
| [`spark_prototype/`](spark_prototype/) | il prototipo dell'algoritmo in Python, con dashboard locale. **Parti dal suo [README](spark_prototype/README.md).** |
| [`spark-dashboard.html`](spark-dashboard.html) | il mockup della dashboard dell'app (Giulia, utente di esempio): si apre direttamente nel browser |

Avvio rapido:

```bash
cd spark_prototype
pip install -r requirements.txt
python dashboard.py        # si apre http://127.0.0.1:8765
```

I dati personali (estratti conto, risultati reali, chiavi API) restano sul computer di chi
usa il prototipo e sono esclusi da git.

"""Return-risk model: probability that the payer returns a prepared packet. Owner: #3.

features.py  run-time features from Readiness, extracted facts and documents (no gold).
train.py     python -m priorauth.risk.train: simulated rows from generator seeds 1-2
             (train) and 3 (test), hidden label rule + 10% noise, logistic regression
             vs XGBoost; writes models/risk.joblib and reports/risk.json.
model.py     score(readiness, facts, documents) -> RiskScore | None, with top 3 SHAP
             factors; returns None if the model, xgboost or shap is unavailable.
"""

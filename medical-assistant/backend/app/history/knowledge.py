"""Curated treatment -> late effect -> symptom table (the traceable path: treatment -> known effect -> symptom).

STARTER TABLE: written from widely documented drug and radiation late effects. A clinician must review and extend it before any real use.
It can be replaced by a UMLS / SNOMED CT export with the same shape.
"""
from __future__ import annotations

KNOWLEDGE = [
    {"id": "anthracycline_cardiotoxicity", "treatment": ["doxorubicin", "adriamycin", "daunorubicin", "epirubicin", "idarubicin", "anthracycline"],
     "effect": "cardiomyopathy / heart failure", "symptoms": ["chest pain", "breathless", "shortness of breath", "dyspnea", "palpitation", "swelling", "heart", "fatigue", "edema"],
     "min_years": 0, "max_years": 30, "basis": "Anthracyclines are known to weaken the heart muscle, sometimes years after treatment.", "suggest": "Consider echocardiography."},
    {"id": "trastuzumab_cardiotoxicity", "treatment": ["trastuzumab", "herceptin"],
     "effect": "heart failure / reduced ejection fraction", "symptoms": ["chest pain", "breathless", "shortness of breath", "dyspnea", "swelling", "heart", "fatigue", "edema"],
     "min_years": 0, "max_years": 10, "basis": "Trastuzumab can cause cardiac dysfunction and heart failure.", "suggest": "Consider echocardiography."},
    {"id": "chest_radiation_heart", "treatment": ["chest radiation", "chest radiotherapy", "mediastinal radiation", "thoracic radiation", "radiotherapy to chest", "radiation therapy"],
     "effect": "coronary artery disease / valve disease", "symptoms": ["chest pain", "breathless", "shortness of breath", "dyspnea", "palpitation", "heart", "angina"],
     "min_years": 10, "max_years": 30, "basis": "Chest radiation can lead to coronary artery disease or valve problems 10-20 years later.", "suggest": "Consider cardiac evaluation (ECG, echocardiography)."},
    {"id": "bleomycin_lung", "treatment": ["bleomycin"],
     "effect": "pulmonary fibrosis", "symptoms": ["breathless", "shortness of breath", "dyspnea", "cough", "chest"],
     "min_years": 0, "max_years": 10, "basis": "Bleomycin is a known cause of lung toxicity and fibrosis.", "suggest": "Consider chest imaging and pulmonary function tests."},
    {"id": "amiodarone_toxicity", "treatment": ["amiodarone"],
     "effect": "pulmonary and thyroid toxicity", "symptoms": ["breathless", "shortness of breath", "cough", "dyspnea", "weight", "palpitation", "fatigue"],
     "min_years": 0, "max_years": 20, "basis": "Long-term amiodarone can cause lung and thyroid toxicity.", "suggest": "Consider chest imaging and thyroid function tests."},
    {"id": "cisplatin_toxicity", "treatment": ["cisplatin"],
     "effect": "kidney injury, neuropathy, hearing loss", "symptoms": ["numbness", "tingling", "hearing", "tinnitus", "kidney", "urine", "swelling"],
     "min_years": 0, "max_years": 20, "basis": "Cisplatin is known to cause nephrotoxicity, peripheral neuropathy and ototoxicity.", "suggest": "Consider kidney function tests and audiometry."},
    {"id": "methotrexate_liver", "treatment": ["methotrexate"],
     "effect": "liver toxicity", "symptoms": ["jaundice", "abdominal pain", "liver", "nausea", "fatigue"],
     "min_years": 0, "max_years": 20, "basis": "Long-term methotrexate can cause liver toxicity.", "suggest": "Consider liver function tests."},
]

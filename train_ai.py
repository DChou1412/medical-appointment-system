import pandas as pd
import joblib
from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.metrics import classification_report

# Load data
df = pd.read_csv("symptom_dataset.csv").dropna()
X = df["text"].astype(str)
y = df["label"].astype(str)

# Split
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

# Model pipeline
model = Pipeline([
    ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=8000)),
    ("clf", LogisticRegression(max_iter=3000))
])

# Train
model.fit(X_train, y_train)

# Evaluate
y_pred = model.predict(X_test)
print(classification_report(y_test, y_pred))

# Save model
joblib.dump(model, "department_classifier.pkl")
print("✅ Saved: department_classifier.pkl")
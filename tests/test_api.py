import csv
from io import StringIO

from sqlalchemy import select

from app.db.models import Merchant, Transaction


def test_statement_upload_classifies_and_persists(client):
    statement = (
        "description,transaction_date,amount\n"
        "STARBUCKS STORE 12,2026-08-01,-5.25\n"
        "LOCAL MYSTERY SHOP 991,2026-08-02,-10.00\n"
    )
    response = client.post(
        "/statements/upload",
        files={"file": ("statement.csv", statement, "text/csv")},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["transaction_count"] == 2
    assert body["classified_count"] == 1
    assert body["unclassified_count"] == 1
    # TypeScript topic: Protect the transaction array and nullable names in the upload response.
    classified, unclassified = body["transactions"]
    assert classified["merchant"] == "Starbucks"
    assert classified["category"] == "Coffee"
    assert unclassified["merchant"] is None
    assert unclassified["category"] is None
    assert unclassified["amount"] == "-10.00"


def test_classify_statement_transaction_from_grid(client, session):
    upload = client.post(
        "/statements/upload",
        files={
            "file": (
                "statement.csv",
                "description,transaction_date,amount\nLOCAL MYSTERY SHOP,2026-08-02,-10.00\n",
                "text/csv",
            )
        },
    ).json()
    transaction = upload["transactions"][0]
    route = f"/statements/{upload['statement_id']}/transactions/{transaction['id']}"
    classification = {"merchant": "Local Mystery Shop", "category": "Office"}

    assert client.patch(route, json={**classification, "merchant": "  "}).status_code == 422
    assert client.patch(
        f"/statements/{upload['statement_id'] + 1}/transactions/{transaction['id']}",
        json=classification,
    ).status_code == 404

    # React topic: The save response has the same row shape as the table's current state.
    response = client.patch(route, json=classification)
    assert response.status_code == 200
    assert response.json() == {
        **transaction,
        **classification,
        "classification_status": "manually_classified",
    }

    session.expire_all()
    saved = session.get(Transaction, transaction["id"])
    assert saved.merchant.canonical_name == "Local Mystery Shop"
    assert saved.category.name == "Office"


def test_output_contains_only_unclassified_and_can_be_reuploaded(client):
    statement = (
        "description,transaction_date,amount\n"
        "STARBUCKS,2026-08-01,-5.25\n"
        "LOCAL MYSTERY SHOP,2026-08-02,-10.00\n"
    )
    upload = client.post(
        "/statements/upload",
        files={"file": ("statement.csv", statement, "text/csv")},
    )
    statement_id = upload.json()["statement_id"]

    output = client.get(f"/statements/{statement_id}/output")
    rows = list(csv.DictReader(StringIO(output.text)))
    assert output.status_code == 200
    assert len(rows) == 1
    assert rows[0]["description"] == "LOCAL MYSTERY SHOP"

    rows[0]["merchant"] = "Local Mystery Shop"
    rows[0]["category"] = "Office"
    correction = StringIO()
    writer = csv.DictWriter(correction, fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)

    response = client.post(
        f"/statements/{statement_id}/reclassify",
        files={"file": ("corrections.csv", correction.getvalue(), "text/csv")},
    )
    assert response.status_code == 200
    assert response.json()["updated_count"] == 1
    assert list(
        csv.DictReader(
            StringIO(client.get(f"/statements/{statement_id}/output").text)
        )
    ) == []


def test_upload_rejects_bad_headers(client):
    response = client.post(
        "/statements/upload",
        files={"file": ("statement.csv", "foo,bar\n1,2\n", "text/csv")},
    )
    assert response.status_code == 400


def test_get_merchant_transactions_returns_all_associated_transactions(
    client, session
):
    statement = (
        "description,transaction_date,amount\n"
        "STARBUCKS STORE 12,2026-08-02,-5.25\n"
        "STARBUCKS,2026-08-01,-4.75\n"
        "WHOLE FOODS,2026-08-03,-64.12\n"
    )
    upload = client.post(
        "/statements/upload",
        files={"file": ("statement.csv", statement, "text/csv")},
    )
    assert upload.status_code == 201

    merchant = session.scalar(
        select(Merchant).where(Merchant.canonical_name == "Starbucks")
    )
    response = client.get("/merchants/starbucks/transactions")

    assert response.status_code == 200
    body = response.json()
    assert body["merchant"] == {"id": merchant.id, "name": "Starbucks"}
    assert body["transaction_count"] == 2
    assert [row["description"] for row in body["transactions"]] == [
        "STARBUCKS",
        "STARBUCKS STORE 12",
    ]
    assert body["transactions"][0]["amount"] == -4.75


def test_get_merchant_transactions_returns_empty_list(client, session):
    merchant = session.scalar(
        select(Merchant).where(Merchant.canonical_name == "Amazon")
    )

    response = client.get(f"/merchants/{merchant.canonical_name}/transactions")

    assert response.status_code == 200
    assert response.json()["transaction_count"] == 0
    assert response.json()["transactions"] == []


def test_get_merchant_transactions_rejects_blank_name(client):
    response = client.get("/merchants/%20/transactions")

    assert response.status_code == 400
    assert response.json() == {"detail": "Merchant name is required."}


def test_get_merchant_transactions_rejects_oversized_name(client):
    response = client.get(f"/merchants/{'a' * 201}/transactions")

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Merchant name must be 200 characters or fewer."
    }


def test_get_merchant_transactions_returns_not_found(client):
    response = client.get("/merchants/Unknown%20Merchant/transactions")

    assert response.status_code == 404
    assert response.json() == {"detail": "Merchant not found."}


#RELEASE 3: Verify spending across statements, including a credit and an unrelated merchant.
def test_get_merchant_spending_across_statements(client):
    statement_rows = {
        "first.csv": "STARBUCKS STORE 12,2026-08-01,-5.25\nWHOLE FOODS,2026-08-02,-64.12\n",
        "second.csv": "STARBUCKS,2026-09-01,-10.10\nSTARBUCKS,2026-09-02,2.00\n",
    }
    for filename, rows in statement_rows.items():
        response = client.post(
            "/statements/upload",
            files={"file": (filename, "description,transaction_date,amount\n" + rows, "text/csv")},
        )
        assert response.status_code == 201

    response = client.get("/merchants/spending", params={"merchant_name": "  sTaRbUcKs  "})

    assert response.status_code == 200
    assert response.json() == {"merchant": "Starbucks", "total_spent": "13.35"}


#RELEASE 3: Distinguish an empty spending history from an invalid or unknown name.
def test_get_merchant_spending_without_matching_transactions(client):
    endpoint = "/merchants/spending"
    response = client.get(endpoint, params={"merchant_name": "Amazon"})

    assert response.status_code == 200
    assert response.json() == {"merchant": "Amazon", "total_spent": "0.00"}
    assert client.get(endpoint, params={"merchant_name": "Star"}).status_code == 404
    assert client.get(endpoint, params={"merchant_name": "   "}).status_code == 400
    assert client.get(endpoint, params={"merchant_name": "a" * 201}).status_code == 400

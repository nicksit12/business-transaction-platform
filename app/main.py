import csv
import hashlib
from io import StringIO
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.dependencies import get_session
from app.db.models import Category, Merchant, MerchantAlias, Statement, Transaction
from app.db.session import engine
from app.scripts.seed_merchants import seed_merchants
from app.services.csv_reader import CSVImportError, CSVReader
from app.services.csv_writer import write_transactions
from app.services.merchant_classifier import MerchantClassifier, normalize_description


#Base.metadata.create_all(bind=engine)
#seed_merchants()

app = FastAPI(
    title="Business Transaction Platform",
    description="Upload, classify, review, and correct transaction statements.",
    version="2.0.0",
)


@app.get("/")
def root():
    return {"message": "Business Transaction Platform", "version": "2.0.0"}



def read_upload(content: bytes) -> StringIO:
    try:
        return StringIO(content.decode("utf-8-sig"))
    except UnicodeDecodeError as error:
        raise HTTPException(status_code=400, detail="The CSV must use UTF-8 encoding.") from error


# TypeScript topic: The API payload maps to the Transaction type in the grid.
def transaction_payload(transaction: Transaction) -> dict:
    return {
        "id": transaction.id,
        "transaction_date": transaction.transaction_date,
        "description": transaction.description,
        "amount": format(transaction.amount, ".2f"),
        "merchant": transaction.merchant.canonical_name if transaction.merchant else None,
        "category": transaction.category.name if transaction.category else None,
        "classification_status": transaction.classification_status,
    }


@app.post("/statements/upload", status_code=201)
async def upload_statement(
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    content = await file.read()
    file_hash = hashlib.sha256(content).hexdigest()

    duplicate = session.scalar(
        select(Statement).where(Statement.file_hash == file_hash)
    )
    if duplicate:
        raise HTTPException(
            status_code=409,
            detail=f"This statement was already uploaded as statement {duplicate.id}.",
        )

    statement = Statement(
        original_filename=file.filename or "statement.csv",
        file_hash=file_hash,
    )

    try:
        transactions = CSVReader().read(read_upload(content), statement)
        if not transactions:
            raise CSVImportError("The statement does not contain any transactions.")
        MerchantClassifier(session).classify(transactions)
        session.add(statement)
        session.commit()
    except CSVImportError as error:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(error)) from error

    unclassified_count = sum(
        transaction.classification_status == "unclassified"
        for transaction in transactions
    )
    return {
        "statement_id": statement.id,
        "filename": statement.original_filename,
        "transaction_count": len(transactions),
        "classified_count": len(transactions) - unclassified_count,
        "unclassified_count": unclassified_count,
        "unclassified_output": f"/statements/{statement.id}/output",
        "reclassification_upload": f"/statements/{statement.id}/reclassify",
        # TypeScript topic: Typed arrays carry the imported rows to React.
        "transactions": [transaction_payload(transaction) for transaction in transactions],
    }


@app.get("/statements/{statement_id}/output")
def output_unclassified_statement(
    statement_id: int,
    session: Session = Depends(get_session),
):
    statement = session.get(Statement, statement_id)
    if statement is None:
        raise HTTPException(status_code=404, detail="Statement not found.")

    transactions = session.scalars(
        select(Transaction)
        .where(
            Transaction.statement_id == statement_id,
            Transaction.classification_status == "unclassified",
        )
        .order_by(Transaction.source_row_number)
    ).all()

    
    output = StringIO()
    # React topic: The table renders JSON; this endpoint serves the legacy CSV API.
    write_transactions(transactions, output)
    filename = f"statement-{statement_id}-unclassified.csv"
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

@app.get("/development/current")
def get_current_categories(
    session: Session=Depends(get_session)
):
    categories = session.scalars(
        select(Category)
        .order_by(Category.name)
        ).all()

    output = StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Name",
        "Type",
    ])

    for category in categories:
        writer.writerow([category.name,
                         category.category_type,])

    filename = "Current-Categories.csv"
    return Response( 
        content = output.getvalue(),
        media_type="text/csv", 
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}

    )

    

    




#RELEASE 3: Share exact, case-insensitive name matching between merchant lookups.
def merchant_name_filter(merchant_name: str):
    normalized_name = merchant_name.strip()
    if not normalized_name:
        raise HTTPException(
            status_code=400,
            detail="Merchant name is required.",
        )

    if len(normalized_name) > 200:
        raise HTTPException(
            status_code=400,
            detail="Merchant name must be 200 characters or fewer.",
        )

    return func.lower(Merchant.canonical_name) == normalized_name.lower()


#RELEASE 3: Aggregate linked transactions across every stored statement.
@app.get("/merchants/spending")
def get_merchant_spending(
    merchant_name: str,
    session: Session = Depends(get_session),
):
    name_filter = merchant_name_filter(merchant_name)
    name, total = session.execute(
        select(func.min(Merchant.canonical_name), func.sum(-Transaction.amount))
        .outerjoin(Transaction, Transaction.merchant_id == Merchant.id)
        .where(name_filter)
    ).one()
    if name is None:
        raise HTTPException(status_code=404, detail="Merchant not found.")

    # Statement amounts record purchases as negatives and credits as positives.
    return {"merchant": name, "total_spent": format(total or 0, ".2f")}


@app.get("/merchants/{merchant_name}/transactions")
def get_merchant_transactions(
    merchant_name: str,
    session: Session = Depends(get_session),
):
    #RELEASE 3: Use the same name filter as the spending summary.
    merchant = session.scalar(select(Merchant).where(merchant_name_filter(merchant_name)))
    if merchant is None:
        raise HTTPException(status_code=404, detail="Merchant not found.")

    transactions = session.scalars(
        select(Transaction)
        .where(Transaction.merchant_id == merchant.id)
        .order_by(Transaction.transaction_date, Transaction.id)
    ).all()

    return {
        "merchant": {
            "id": merchant.id,
            "name": merchant.canonical_name,
        },
        "transaction_count": len(transactions),
        "transactions": [
            {
                "id": transaction.id,
                "statement_id": transaction.statement_id,
                "source_row_number": transaction.source_row_number,
                "transaction_date": transaction.transaction_date,
                "description": transaction.description,
                "amount": transaction.amount,
                "category_id": transaction.category_id,
                "classification_status": transaction.classification_status,
                "classification_confidence": transaction.classification_confidence,
            }
            for transaction in transactions
        ],
    }


@app.post("/development/reset")
def reset_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    seed_merchants()

    return {
        "message" : "Database recreated and reseeded."
    }


# TypeScript topic: This body matches the ClassificationInput request type.
class ClassificationInput(BaseModel):
    merchant: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    category: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ]


@app.patch("/statements/{statement_id}/transactions/{transaction_id}")
def classify_statement_transaction(
    statement_id: int,
    transaction_id: int,
    classification: ClassificationInput,
    session: Session = Depends(get_session),
):
    transaction = session.scalar(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.statement_id == statement_id,
        )
    )
    if transaction is None:
        raise HTTPException(
            status_code=404, detail="Transaction not found in this statement."
        )

    try:
        apply_classification(
            session, transaction, classification.merchant, classification.category
        )
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Merchant or category data changed while saving. Try again.",
        ) from error

    # React topic: Use the saved row to update component state after submission.
    return transaction_payload(transaction)


@app.post("/statements/{statement_id}/reclassify")
async def reclassify_transactions(
    statement_id: int,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
):
    statement = session.get(Statement, statement_id)
    if statement is None:
        raise HTTPException(status_code=404, detail="Statement not found.")

    reader = csv.DictReader(read_upload(await file.read()))
    required_headers = {"transaction_id", "merchant", "category"}
    if not reader.fieldnames or not required_headers.issubset(reader.fieldnames):
        raise HTTPException(
            status_code=400,
            detail="The correction CSV requires transaction_id, merchant, and category.",
        )

    updated_ids = []
    for row_number, row in enumerate(reader, start=2):
        try:
            transaction_id = int(row["transaction_id"])
        except (TypeError, ValueError):
            session.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Invalid transaction_id on row {row_number}.",
            )

        merchant_name = (row["merchant"] or "").strip()
        category_name = (row["category"] or "").strip()
        if not merchant_name or not category_name:
            session.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Merchant and category are required on row {row_number}.",
            )

        transaction = session.scalar(
            select(Transaction).where(
                Transaction.id == transaction_id,
                Transaction.statement_id == statement_id,
            )
        )
        if transaction is None:
            session.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Transaction {transaction_id} is not in statement {statement_id}.",
            )

        # React topic: The CSV route shares the grid form's classification rules.
        apply_classification(session, transaction, merchant_name, category_name)
        updated_ids.append(transaction.id)

    session.commit()
    return {
        "statement_id": statement_id,
        "updated_count": len(updated_ids),
        "updated_transaction_ids": updated_ids,
    }


# React topic: The form and CSV upload persist classifications through the same logic.
def apply_classification(
    session: Session, transaction: Transaction, merchant_name: str, category_name: str
) -> None:
    category = get_or_create_category(session, category_name)
    merchant = get_or_create_merchant(session, merchant_name, category)
    get_or_create_alias(session, merchant, merchant_name)

    transaction.merchant = merchant
    transaction.category = category
    transaction.classification_status = "manually_classified"
    transaction.classification_confidence = 100.0


def get_or_create_category(session: Session, name: str) -> Category:
    category = session.scalar(select(Category).where(Category.name == name))
    if category is None:
        category = Category(name=name, category_type="expense")
        session.add(category)
        session.flush()
    return category


def get_or_create_merchant(
    session: Session, name: str, category: Category
) -> Merchant:
    merchant = session.scalar(
        select(Merchant).where(Merchant.canonical_name == name)
    )
    if merchant is None:
        merchant = Merchant(canonical_name=name, default_category=category)
        session.add(merchant)
        session.flush()
    else:
        merchant.default_category = category
    return merchant


def get_or_create_alias(
    session: Session, merchant: Merchant, merchant_name: str
) -> MerchantAlias:
    normalized_alias = normalize_description(merchant_name)
    alias = session.scalar(
        select(MerchantAlias).where(
            MerchantAlias.normalized_alias == normalized_alias
        )
    )
    if alias is None:
        alias = MerchantAlias(
            merchant=merchant,
            normalized_alias=normalized_alias,
        )
        session.add(alias)
        session.flush()

    return alias

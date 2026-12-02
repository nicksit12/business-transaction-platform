import { useRef, useState } from 'react'
import type { ChangeEvent, DragEvent, FormEvent } from 'react'
// #RELEASE 3: Show the merchant lookup alongside statement uploads.
import MerchantSpending from './MerchantSpending'
// React and TypeScript topic: Import the child component and its type separately.
import TransactionReview from './TransactionReview'
import type { Transaction } from './TransactionReview'
// TypeScript topic: Import the local image so Vite can resolve its URL.

import './App.css'

// TypeScript topic: The upload response includes a typed array of transaction rows.
type UploadResult = {
  statement_id: number
  transactions: Transaction[]
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function App() {
  const inputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [isUploading, setIsUploading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<UploadResult | null>(null)

  // React topic: Derive summary counts from the same state that feeds the table.
  const unclassifiedCount = result?.transactions.filter(
    (transaction) => transaction.classification_status === 'unclassified',
  ).length ?? 0

  // React topic: Update the matching row immutably with a functional state setter.
  const updateTransaction = (statementId: number, updatedTransaction: Transaction) => {
    setResult((current) => {
      if (current?.statement_id !== statementId) return current

      return {
        ...current,
        transactions: current.transactions.map((transaction) =>
          transaction.id === updatedTransaction.id ? updatedTransaction : transaction,
        ),
      }
    })
  }

  const chooseFile = (nextFile?: File) => {
    // React topic: Guard file changes while the current upload is in progress.
    if (!nextFile || isUploading) return
    setError('')
    setResult(null)

    if (!nextFile.name.toLowerCase().endsWith('.csv')) {
      setFile(null)
      setError('Please choose a CSV statement.')
      return
    }

    setFile(nextFile)
  }

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    chooseFile(event.target.files?.[0])
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setIsDragging(false)
    chooseFile(event.dataTransfer.files[0])
  }

  const clearFile = () => {
    setFile(null)
    setResult(null)
    setError('')
    if (inputRef.current) inputRef.current.value = ''
  }

  const uploadStatement = async (event: FormEvent) => {
    event.preventDefault()
    if (!file || isUploading) return

    setIsUploading(true)
    setError('')
    setResult(null)

    const formData = new FormData()
    formData.append('file', file)

    try {
      const response = await fetch('/statements/upload', {
        method: 'POST',
        body: formData,
      })
      const payload = await response.json()

      if (!response.ok) {
        throw new Error(payload.detail || 'The statement could not be uploaded.')
      }

      setResult(payload as UploadResult)
    } catch (uploadError) {
      setError(
        uploadError instanceof Error
          ? uploadError.message
          : 'The statement could not be uploaded.',
      )
    } finally {
      setIsUploading(false)
    }
  }

  const categories = [...new Set(
    result?.transactions 
    .map((transaction) => transaction.category)
    .filter((category): category is string => category !== null) ?? []
  )
]

  return (
    <main className="page-shell">
      <nav className="topbar" aria-label="Primary navigation">
        <a className="brand" href="/" aria-label="Ledger home">
          <span className="brand-mark" aria-hidden="true">
            {/* React topic: Use the imported URL in a JSX attribute. */}
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/></svg>
          </span>
          <span>Ledger</span>
        </a>
        <span className="environment"><i /> Development</span>
      </nav>

      <section className="content">
        <header className="intro">
          <span className="eyebrow">Statements</span>
          <h1>Import a bank statement</h1>
          <p>
            Upload a CSV and we’ll store its transactions, match known merchants,
            and flag anything that needs your review.
          </p>
        </header>

        <form className="upload-card" onSubmit={uploadStatement}>
          <div
            className={`drop-zone ${isDragging ? 'is-dragging' : ''} ${file ? 'has-file' : ''}`}
            onDragEnter={(event) => {
              event.preventDefault()
              setIsDragging(true)
            }}
            onDragOver={(event) => event.preventDefault()}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
          >
            {/* React topic: Bind the file control's disabled state to upload state. */}
            <input
              ref={inputRef}
              id="statement-file"
              type="file"
              accept=".csv,text/csv"
              disabled={isUploading}
              onChange={handleFileChange}
            />

            {file ? (
              <div className="selected-file">
                <span className="file-icon" aria-hidden="true">
                  <svg viewBox="0 0 24 24">
                    <path d="M7 3.5h7l4 4v13H7zM14 3.5v4h4M9.5 15.5l1.6 1.6 3.8-4" />
                  </svg>
                </span>
                <div>
                  <strong>{file.name}</strong>
                  <span>{formatBytes(file.size)} · CSV document</span>
                </div>
                {/* React topic: Disable the removal action during an upload. */}
                <button className="remove-file" type="button" onClick={clearFile} disabled={isUploading} aria-label="Remove file">
                  <svg viewBox="0 0 24 24" aria-hidden="true">
                    <path d="m8 8 8 8M16 8l-8 8" />
                  </svg>
                </button>
              </div>
            ) : (
              <label htmlFor="statement-file">
                <span className="upload-icon" aria-hidden="true">
                  <svg viewBox="0 0 24 24">
                    <path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5M5 14v5h14v-5" />
                  </svg>
                </span>
                <strong>Drop your statement here</strong>
                <span>or <u>browse your files</u></span>
                <small>CSV files only</small>
              </label>
            )}
          </div>

          {error && (
            <div className="message error-message" role="alert">
              <span aria-hidden="true">!</span>
              {error}
            </div>
          )}

          {result && (
            <section className="result" aria-live="polite">
              <div className="result-heading">
                <span className="success-icon" aria-hidden="true">✓</span>
                <div>
                  <strong>Statement imported</strong>
                  <span>Statement #{result.statement_id} is ready to review.</span>
                </div>
              </div>
              {/* React topic: Render summary values derived from transaction state. */}
              <dl>
                <div><dt>Transactions</dt><dd>{result.transactions.length}</dd></div>
                <div><dt>Classified</dt><dd>{result.transactions.length - unclassifiedCount}</dd></div>
                <div><dt>Needs review</dt><dd>{unclassifiedCount}</dd></div>
              </dl>
            </section>
          )}

          <button className="submit-button" type="submit" disabled={!file || isUploading}>
            {isUploading ? <><span className="spinner" /> Uploading…</> : 'Upload statement'}
          </button>
        </form>

        <aside className="format-note">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="12" cy="12" r="9" />
            <path d="M12 11v5M12 8h.01" />
          </svg>
          <div>
            <strong>Expected columns</strong>
            <p><code>description</code>, <code>transaction_date</code>, and <code>amount</code>. Chase CSV exports are supported too.</p>
          </div>
        </aside>
        {/* #RELEASE 3: The lookup is available before a statement is uploaded. */}
        <MerchantSpending />
      </section>
      {/* React topic: Conditionally render a child with typed props and a statement key. */}

      {result && (
        <>
        <div className="category-list">
          <h2> Categories </h2>
          <ul> 
              {categories.map((category) => (<li key={category}>{category} </li>))}
          </ul>

        </div>
        <TransactionReview
          key={result.statement_id}
          statementId={result.statement_id}
          transactions={result.transactions}
          onTransactionSaved={updateTransaction}
        />
        </>
      )}
    </main>
  )
}

export default App

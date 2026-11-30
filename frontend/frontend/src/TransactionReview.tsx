import { useState } from 'react'
import type { FormEvent } from 'react'

// TypeScript topic: Literal unions and nullable fields describe the API data.
type ClassificationStatus = 'unclassified' | 'classified' | 'manually_classified'

export type Transaction = {
  id: number
  transaction_date: string
  description: string
  amount: string
  merchant: string | null
  category: string | null
  classification_status: ClassificationStatus
}

type ClassificationInput = { merchant: string; category: string }
type Filter = 'unclassified' | 'all' | 'custom'
type ReviewProps = {
  statementId: number
  transactions: Transaction[]
  onTransactionSaved: (statementId: number, transaction: Transaction) => void
}

// TypeScript topic: Record requires a display label for every status.
const statusLabels: Record<ClassificationStatus, string> = {
  unclassified: 'Unclassified',
  classified: 'Classified',
  manually_classified: 'Manually classified',
}

export default function TransactionReview({
  statementId,
  transactions,
  onTransactionSaved,
}: ReviewProps) {
  // React topic: Controlled selects and inputs keep their values in component state.
  const [filter, setFilter] = useState<Filter>('unclassified')
  const [merchantQuery, setMerchantQuery] = useState('')
  const [editing, setEditing] = useState<Transaction | null>(null)

  // React topic: Derive the visible rows from props and filter state on each render.
  const query = merchantQuery.trim().toLowerCase()
  const visibleTransactions = transactions.filter((transaction) => {
    if (filter === 'unclassified') return transaction.classification_status === 'unclassified'
    if (filter === 'custom') {
      return (transaction.merchant ?? transaction.description).toLowerCase().includes(query)
    }
    return true
  })

  return (
    <section className="transaction-review" aria-labelledby="transaction-heading">
      <div className="review-header">
        <h2 id="transaction-heading">Statement transactions</h2>
        <div className="review-filters">
          <label>
            Show
            <select value={filter} onChange={(event) => {
              // TypeScript topic: Narrow the native select value to a supported filter.
              const value = event.currentTarget.value
              if (value === 'unclassified' || value === 'all' || value === 'custom') setFilter(value)
            }}>
              <option value="unclassified">Unclassified</option>
              <option value="all">All transactions</option>
              <option value="custom">Custom merchant search</option>
            </select>
          </label>
          {/* React topic: Render the search input only for the custom filter. */}
          {filter === 'custom' && (
            <label>
              Search merchant
              <input
                type="search"
                placeholder="Merchant or unmatched description"
                value={merchantQuery}
                onChange={(event) => setMerchantQuery(event.currentTarget.value)}
              />
            </label>
          )}
        </div>
        <p role="status">Showing {visibleTransactions.length} of {transactions.length} transactions</p>
      </div>

      {/* React topic: A keyed child starts a fresh form for each selected row. */}
      {editing && (
        <ClassificationEditor
          key={editing.id}
          statementId={statementId}
          transaction={editing}
          onCancel={() => setEditing(null)}
          onSave={(updated) => {
            onTransactionSaved(statementId, updated)
            setEditing(null)
          }}
        />
      )}

      {visibleTransactions.length > 0 ? (
        <div className="transaction-scroll" role="region" aria-label="Transaction table" tabIndex={0}>
          <table className="transaction-table" aria-labelledby="transaction-heading">
            <thead>
              <tr>
                <th scope="col">Date</th>
                <th scope="col">Description</th>
                <th scope="col" className="transaction-amount">Amount</th>
                <th scope="col">Merchant</th>
                <th scope="col">Category</th>
                <th scope="col">Status</th>
                <th scope="col">Action</th>
              </tr>
            </thead>
            <tbody>
              {/* React topic: Map rows to JSX with their persistent IDs as keys. */}
              {visibleTransactions.map((transaction) => (
                <tr key={transaction.id}>
                  <td><time dateTime={transaction.transaction_date}>{transaction.transaction_date}</time></td>
                  <td>{transaction.description}</td>
                  <td className="transaction-amount">{transaction.amount}</td>
                  <td>{transaction.merchant ?? '—'}</td>
                  <td>{transaction.category ?? '—'}</td>
                  <td>{statusLabels[transaction.classification_status]}</td>
                  <td>
                    <button
                      className="transaction-button"
                      type="button"
                      disabled={editing !== null}
                      onClick={() => setEditing(transaction)}
                      aria-label={`${transaction.classification_status === 'unclassified' ? 'Classify' : 'Edit'} ${transaction.description}`}
                    >
                      {transaction.classification_status === 'unclassified' ? 'Classify' : 'Edit'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="transaction-empty">
          {filter === 'unclassified' ? 'No transactions need classification.' : 'No transactions match this filter.'}
        </p>
      )}
    </section>
  )
}

// TypeScript topic: Typed callback props let the form pass a saved row to its parent.
type EditorProps = {
  statementId: number
  transaction: Transaction
  onCancel: () => void
  onSave: (transaction: Transaction) => void
}

function ClassificationEditor({ statementId, transaction, onCancel, onSave }: EditorProps) {
  const [merchant, setMerchant] = useState(transaction.merchant ?? '')
  const [category, setCategory] = useState(transaction.category ?? '')
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState('')

  // React and TypeScript topic: A typed form event submits controlled fields asynchronously.
  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const body: ClassificationInput = { merchant: merchant.trim(), category: category.trim() }
    if (!body.merchant || !body.category || isSaving) return

    setIsSaving(true)
    setError('')

    try {
      const response = await fetch(`/statements/${statementId}/transactions/${transaction.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      const payload = await response.json()
      if (!response.ok) {
        throw new Error(typeof payload.detail === 'string' ? payload.detail : 'Could not save the classification.')
      }

      onSave(payload as Transaction)
    } catch (saveError) {
      // TypeScript topic: instanceof narrows a caught value before reading its message.
      setError(saveError instanceof Error ? saveError.message : 'Could not save the classification.')
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <form className="classification-editor" onSubmit={save} aria-labelledby="classification-heading">
      <h3 id="classification-heading">Classify {transaction.description}</h3>
      {/* React topic: Controlled inputs support a new or existing merchant and category. */}
      <fieldset disabled={isSaving}>
        <label>
          Merchant
          <input autoFocus value={merchant} onChange={(event) => setMerchant(event.currentTarget.value)} required maxLength={200} />
        </label>
        <label>
          Category
          <input value={category} onChange={(event) => setCategory(event.currentTarget.value)} required maxLength={100} />
        </label>
      </fieldset>
      {error && <p className="message error-message" role="alert">{error}</p>}
      <div className="classification-actions">
        <button className="transaction-button" type="button" onClick={onCancel} disabled={isSaving}>Cancel</button>
        <button className="transaction-button save-classification" type="submit" disabled={isSaving || !merchant.trim() || !category.trim()}>
          {isSaving ? 'Saving…' : 'Save classification'}
        </button>
      </div>
    </form>
  )
}

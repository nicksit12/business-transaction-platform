// #RELEASE 3: Look up a merchant's net spending across all stored statements.
import { useState } from 'react'
import type { FormEvent } from 'react'

type SpendingResult = { merchant: string; total_spent: string }

export default function MerchantSpending() {
  const [merchantName, setMerchantName] = useState('')
  const [result, setResult] = useState<SpendingResult | null>(null)
  const [error, setError] = useState('')
  const [isSearching, setIsSearching] = useState(false)

  const search = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const name = merchantName.trim()
    if (!name || isSearching) return

    setIsSearching(true)
    setResult(null)
    setError('')

    try {
      const params = new URLSearchParams({ merchant_name: name })
      const response = await fetch(`/merchants/spending?${params}`)
      if (response.status === 404) {
        setError('Merchant not found. Check the merchant name and try again.')
      } else if (response.ok) {
        setResult(await response.json() as SpendingResult)
      } else {
        setError('The spending total could not be loaded.')
      }
    } catch {
      setError('The spending total could not be loaded.')
    } finally {
      setIsSearching(false)
    }
  }

  return (
    <form className="upload-card merchant-spending" onSubmit={search} aria-labelledby="merchant-spending-heading">
      <h2 id="merchant-spending-heading">Merchant spending</h2>
      <label htmlFor="spending-merchant-name">Merchant name</label>
      <input
        id="spending-merchant-name"
        type="search"
        value={merchantName}
        onChange={(event) => setMerchantName(event.currentTarget.value)}
        maxLength={200}
        required
        readOnly={isSearching}
      />
      <button className="submit-button" type="submit" disabled={!merchantName.trim() || isSearching}>
        {isSearching ? 'Searching…' : 'Find total spent'}
      </button>
      {error && <p className="message error-message" role="alert">{error}</p>}
      <div role="status">
        {result && (
          <div className="result merchant-spending-total">
            <strong>{result.merchant}</strong>
            <p>Net spending across all statements <strong>{result.total_spent}</strong></p>
          </div>
        )}
      </div>
    </form>
  )
}

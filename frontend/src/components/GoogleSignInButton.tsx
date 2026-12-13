import { useEffect, useRef, useState } from 'react'

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (cfg: {
            client_id: string
            callback: (res: { credential?: string }) => void
            auto_select?: boolean
          }) => void
          renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void
        }
      }
    }
  }
}

export function GoogleSignInButton({
  clientId,
  onCredential,
  onError,
}: {
  clientId: string
  onCredential: (jwt: string) => void
  onError?: (msg: string) => void
}) {
  const hostRef = useRef<HTMLDivElement>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!clientId) return
    let cancelled = false

    const renderBtn = () => {
      if (cancelled || !hostRef.current || !window.google?.accounts?.id) return
      hostRef.current.innerHTML = ''
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: (res) => {
          if (res?.credential) onCredential(res.credential)
          else onError?.('Google did not return a credential.')
        },
      })
      window.google.accounts.id.renderButton(hostRef.current, {
        theme: 'outline',
        size: 'large',
        width: 340,
        text: 'signin_with',
        shape: 'rectangular',
      })
    }

    if (window.google?.accounts?.id) {
      renderBtn()
      return () => {
        cancelled = true
      }
    }

    const existing = document.querySelector<HTMLScriptElement>('script[data-gis="true"]')
    if (existing) {
      existing.addEventListener('load', renderBtn)
      return () => {
        cancelled = true
        existing.removeEventListener('load', renderBtn)
      }
    }

    const script = document.createElement('script')
    script.src = 'https://accounts.google.com/gsi/client'
    script.async = true
    script.defer = true
    script.dataset.gis = 'true'
    script.onload = renderBtn
    script.onerror = () => {
      if (!cancelled) {
        setFailed(true)
        onError?.('Unable to load Google Sign-In script (check internet connection).')
      }
    }
    document.head.appendChild(script)

    return () => {
      cancelled = true
    }
  }, [clientId])

  if (failed) {
    return (
      <div className="text-xs text-amber-700 dark:text-amber-300 border rounded p-2">
        Could not load Google Sign-In script offline. Use Local Profile Sign-In below.
      </div>
    )
  }

  return <div ref={hostRef} className="flex justify-center min-h-[42px]" />
}

import type { ReactNode } from 'react'

export function Skeleton({ className = '' }: { className?: string }) {
  return <span aria-hidden="true" className={`skeleton block ${className}`} />
}

export function SkeletonText({ lines = 2, className = '' }: { lines?: number; className?: string }) {
  return (
    <span aria-hidden="true" className={`block space-y-2 ${className}`}>
      {Array.from({ length: lines }, (_, index) => (
        <span
          key={index}
          className="skeleton block h-3"
          style={{ width: index === lines - 1 ? '65%' : '100%' }}
        />
      ))}
    </span>
  )
}

/** Placeholder card grid shown while the first data request is in flight. */
export function SkeletonCards({ count = 3 }: { count?: number }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-hidden="true">
      {Array.from({ length: count }, (_, index) => (
        <div key={index} className="card space-y-3">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-6 w-16" />
          <SkeletonText lines={2} />
        </div>
      ))}
    </div>
  )
}

/** Wraps a skeleton block with a polite status message for screen readers. */
export function LoadingRegion({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div role="status" aria-live="polite" aria-label={label}>
      <span className="sr-only">Loading...</span>
      {children}
    </div>
  )
}

import './globals.css'
import type { Metadata } from 'next'

export const metadata: Metadata = {
  title: 'Sentinel Prospecting',
  description: 'Intelligent gold prospecting platform powered by sentinelpeaksolutions.com',
  keywords: 'gold prospecting, placer mining, LIDAR, flow analysis, California gold',
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="en">
      <body className="bg-gray-50">
        {children}
      </body>
    </html>
  )
}
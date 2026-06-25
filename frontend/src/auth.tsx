import { createContext, useContext } from 'react'
import type { UserProfile } from './types'

export interface AuthContextValue {
  user: UserProfile
  logout: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth() {
  const value = useContext(AuthContext)
  if (!value) {
    throw new Error('AuthContext is missing')
  }
  return value
}

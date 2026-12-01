import { createPinia } from 'pinia'

/** Single Pinia instance so router guards can resolve stores outside a component. */
export const pinia = createPinia()

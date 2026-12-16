import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface AiGatewaySettings {
  apiKey: string
  baseUrl: string
  model: string
}

const STORAGE_KEY = 'gf.aiGateway'

function readStored(): AiGatewaySettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return { apiKey: '', baseUrl: '', model: '' }
    const parsed = JSON.parse(raw) as Partial<AiGatewaySettings>
    return {
      apiKey: typeof parsed.apiKey === 'string' ? parsed.apiKey : '',
      baseUrl: typeof parsed.baseUrl === 'string' ? parsed.baseUrl : '',
      model: typeof parsed.model === 'string' ? parsed.model : '',
    }
  } catch {
    return { apiKey: '', baseUrl: '', model: '' }
  }
}

/**
 * Bring-your-own-key gateway settings for the AI suggestion panel.
 * Persisted only in this browser's localStorage; never written to the backend or logs.
 */
export const useAiSettingsStore = defineStore('ai-settings', () => {
  const settings = ref<AiGatewaySettings>(readStored())

  function save(next: AiGatewaySettings): void {
    settings.value = {
      apiKey: next.apiKey.trim(),
      baseUrl: next.baseUrl.trim(),
      model: next.model.trim(),
    }
    try {
      if (settings.value.apiKey || settings.value.baseUrl || settings.value.model) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(settings.value))
      } else {
        localStorage.removeItem(STORAGE_KEY)
      }
    } catch {
      /* storage unavailable: settings stay in memory for this session */
    }
  }

  return { settings, save }
})

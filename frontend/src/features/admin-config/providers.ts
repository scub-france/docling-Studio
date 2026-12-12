/**
 * The providers Settings offers to write Ask's answers (#464, #468): how each
 * is shown and what it needs. The server keeps the addresses; this is what a
 * person sees: the logo, the name, who the passages go to, where to get a
 * key and the models worth suggesting.
 *
 * Logos: Lobe Icons (MIT, github.com/lobehub/lobe-icons), inlined as files.
 */
import anthropicLogo from './ui/logos/anthropic.svg'
import deepseekLogo from './ui/logos/deepseek.svg'
import geminiLogo from './ui/logos/gemini.svg'
import groqLogo from './ui/logos/groq.svg'
import mistralLogo from './ui/logos/mistral.svg'
import ollamaLogo from './ui/logos/ollama.svg'
import openaiLogo from './ui/logos/openai.svg'
import openrouterLogo from './ui/logos/openrouter.svg'
import type { AskProvider } from './types'

export interface ProviderInfo {
  id: AskProvider
  name: string
  /** The provider's logo; none for a server of one's own. */
  logo: string | null
  /** Who the passages are sent to; none for a model on this machine. */
  company: string | null
  /** The environment variable that may bring the key. */
  keyVariable: string | null
  /** Where an account makes a key. */
  keyUrl: string | null
  /** Models suggested in the model field; any other can be typed. */
  models: string[]
  /** A server of one's own may need no key. */
  keyOptional?: boolean
}

export const PROVIDERS: ProviderInfo[] = [
  {
    id: 'ollama',
    name: 'Ollama',
    logo: ollamaLogo,
    company: null,
    keyVariable: null,
    keyUrl: null,
    models: [],
  },
  {
    id: 'anthropic',
    name: 'Claude',
    logo: anthropicLogo,
    company: 'Anthropic',
    keyVariable: 'ANTHROPIC_API_KEY',
    keyUrl: 'https://console.anthropic.com/settings/keys',
    models: ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'],
  },
  {
    id: 'openai',
    name: 'OpenAI',
    logo: openaiLogo,
    company: 'OpenAI',
    keyVariable: 'OPENAI_API_KEY',
    keyUrl: 'https://platform.openai.com/api-keys',
    models: ['gpt-5-mini', 'gpt-5', 'gpt-5-nano'],
  },
  {
    id: 'mistral',
    name: 'Mistral',
    logo: mistralLogo,
    company: 'Mistral AI',
    keyVariable: 'MISTRAL_API_KEY',
    keyUrl: 'https://console.mistral.ai/api-keys',
    models: ['mistral-medium-latest', 'mistral-large-latest', 'mistral-small-latest'],
  },
  {
    id: 'gemini',
    name: 'Gemini',
    logo: geminiLogo,
    company: 'Google',
    keyVariable: 'GEMINI_API_KEY',
    keyUrl: 'https://aistudio.google.com/apikey',
    models: ['gemini-flash-latest', 'gemini-pro-latest'],
  },
  {
    id: 'openrouter',
    name: 'OpenRouter',
    logo: openrouterLogo,
    company: 'OpenRouter',
    keyVariable: 'OPENROUTER_API_KEY',
    keyUrl: 'https://openrouter.ai/keys',
    models: ['openrouter/auto'],
  },
  {
    id: 'groq',
    name: 'Groq',
    logo: groqLogo,
    company: 'Groq',
    keyVariable: 'GROQ_API_KEY',
    keyUrl: 'https://console.groq.com/keys',
    models: ['openai/gpt-oss-120b', 'llama-3.3-70b-versatile'],
  },
  {
    id: 'deepseek',
    name: 'DeepSeek',
    logo: deepseekLogo,
    company: 'DeepSeek',
    keyVariable: 'DEEPSEEK_API_KEY',
    keyUrl: 'https://platform.deepseek.com/api_keys',
    models: ['deepseek-chat', 'deepseek-reasoner'],
  },
  {
    id: 'custom',
    name: 'OpenAI-compatible',
    logo: null,
    company: null,
    keyVariable: null,
    keyUrl: null,
    models: [],
    keyOptional: true,
  },
]

export function providerInfo(id: AskProvider): ProviderInfo {
  return PROVIDERS.find((provider) => provider.id === id) ?? PROVIDERS[0]
}

/** Who the passages go to for `custom`: the host of its address. */
export function hostOf(url: string): string | null {
  try {
    return new URL(url).hostname || null
  } catch {
    return null
  }
}

/**
 * The providers Settings offers to write Ask's answers (#464, #468): how each
 * is shown and what it needs. The server keeps the addresses; this is what a
 * person sees: the logo, the name, who the passages go to, where to get a
 * key and the models worth suggesting.
 *
 * Logos: Lobe Icons (MIT, github.com/lobehub/lobe-icons), inlined as files;
 * Tetra's is its own site's.
 */
import anthropicLogo from './ui/logos/anthropic.svg'
import deepseekLogo from './ui/logos/deepseek.svg'
import geminiLogo from './ui/logos/gemini.svg'
import groqLogo from './ui/logos/groq.svg'
import mistralLogo from './ui/logos/mistral.svg'
import ollamaLogo from './ui/logos/ollama.svg'
import openaiLogo from './ui/logos/openai.svg'
import openrouterLogo from './ui/logos/openrouter.svg'
import tetraLogo from './ui/logos/tetra.svg'
import type { AskProvider, LocalProvider } from './types'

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
    id: 'tetra',
    name: 'Tetra',
    logo: tetraLogo,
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

/** How a provider is shown; the first one for an id this page does not know. */
export function findProvider(id: AskProvider): ProviderInfo {
  return PROVIDERS.find((provider) => provider.id === id) ?? PROVIDERS[0]
}

/** Who the passages go to for `custom`: the host of its address. */
export function readHost(url: string): string | null {
  try {
    return new URL(url).hostname || null
  } catch {
    return null
  }
}

/** A model worth downloading into a local runtime, and its size on disk. */
export interface RecommendedModel {
  name: string
  sizeGb: number
}

/**
 * How to get a local runtime running (#470), and what to download into it
 * first. Sizes as each runtime's library gives them.
 */
export interface LocalRuntimeInfo {
  downloadUrl: string
  /** A command that installs it, where there is one for every system. */
  installCommand: string | null
  /** The command that starts it, once installed. */
  startCommand: string
  recommended: RecommendedModel[]
}

export const LOCAL_RUNTIMES: Record<LocalProvider, LocalRuntimeInfo> = {
  ollama: {
    downloadUrl: 'https://ollama.com/download',
    installCommand: null,
    startCommand: 'ollama serve',
    recommended: [
      { name: 'qwen3:4b', sizeGb: 2.5 },
      { name: 'gemma3:4b', sizeGb: 3.3 },
      { name: 'granite3.3:8b', sizeGb: 4.9 },
    ],
  },
  tetra: {
    downloadUrl: 'https://pjmalandrino.github.io/llvq-tetra/',
    installCommand:
      'curl -fsSL https://github.com/pjmalandrino/llvq-tetra/releases/latest/download/install.sh | sh',
    startCommand: 'llvq serve',
    // Qwen3 at 2.7 bits a weight: the 4B in 1.42 GB.
    recommended: [
      { name: 'qwen3:4b', sizeGb: 1.42 },
      { name: 'qwen3:8b', sizeGb: 2.82 },
      { name: 'qwen3:14b', sizeGb: 5.09 },
    ],
  },
}

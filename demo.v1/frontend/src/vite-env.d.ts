/// <reference types="vite/client" />

declare module 'virtual:vrm-catalog' {
  const catalog: Array<{ id: string; label: string; file: string; url: string }>
  export default catalog
}

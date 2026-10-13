export interface سطر {
  منتج: string
  سعر: number
}

export function اعرض_الفاتورة(أسطر: سطر[]): string {
  return أسطر.map((س) => `${س.منتج}: ${س.سعر}`).join('\n')
}

const BY_EXTENSION: Record<string, string> = {
  pdf: "application/pdf",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  png: "image/png",
  webp: "image/webp",
  heic: "image/heic",
  heif: "image/heic",
}

/** Тип файла для загрузки. Часть браузеров отдаёт HEIC с пустым или общим типом, тогда тип
 * берётся по расширению. Настоящую проверку по содержимому делает сервер. */
export function fileType(file: { name: string; type: string }): string {
  if (file.type === "image/heif") return "image/heic"
  if (file.type && file.type !== "application/octet-stream") return file.type
  const extension = file.name.toLowerCase().split(".").at(-1) ?? ""
  return BY_EXTENSION[extension] ?? "application/octet-stream"
}

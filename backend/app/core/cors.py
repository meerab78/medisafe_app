def get_cors_origins(text):
    # "https://a.com, http://b.com" becomes ["https://a.com", "http://b.com"]
    if text is None:
        return []

    origins = []
    for part in text.split(","):
        part = part.strip()
        if part != "":
            origins.append(part)
    return origins
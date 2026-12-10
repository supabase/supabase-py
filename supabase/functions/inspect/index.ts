Deno.serve(async (req) => {
  const url = new URL(req.url);
  const contentType = req.headers.get("content-type") ?? "";
  let form = null;
  if (
    contentType.startsWith("multipart/form-data") ||
    contentType.startsWith("application/x-www-form-urlencoded")
  ) {
    form = Object.fromEntries(
      [...(await req.formData()).entries()].map(([key, value]) => [
        key,
        typeof value === "string" ? value : { name: value.name, size: value.size },
      ]),
    );
  }
  return Response.json({
    method: req.method,
    headers: Object.fromEntries(req.headers.entries()),
    query: Object.fromEntries(url.searchParams.entries()),
    form,
  });
});

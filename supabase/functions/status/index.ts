Deno.serve((req) => {
  const params = new URL(req.url).searchParams;
  const code = Number(params.get("code") ?? "200");
  const headers = new Headers();
  if (params.has("relay")) headers.set("x-relay-error", "true");
  if (params.has("text")) {
    return new Response(params.get("text"), { status: code, headers });
  }
  return Response.json({ error: `status ${code}` }, { status: code, headers });
});

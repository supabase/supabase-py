Deno.serve(async (req) => {
  const headers = new Headers({ "x-method": req.method });
  const contentType = req.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  return new Response(await req.arrayBuffer(), { headers });
});

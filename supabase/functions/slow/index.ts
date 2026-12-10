Deno.serve(async (req) => {
  const seconds = Number(new URL(req.url).searchParams.get("seconds") ?? "2");
  await new Promise((resolve) => setTimeout(resolve, seconds * 1000));
  return new Response("done");
});

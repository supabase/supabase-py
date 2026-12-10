Deno.serve((req) => {
  const params = new URL(req.url).searchParams;
  const count = Number(params.get("count") ?? "3");
  const delay = Number(params.get("delay") ?? "0.05") * 1000;
  const encoder = new TextEncoder();
  const body = new ReadableStream({
    async start(controller) {
      for (let index = 0; index < count; index++) {
        controller.enqueue(encoder.encode(`id: ${index}\ndata: event ${index}\n\n`));
        await new Promise((resolve) => setTimeout(resolve, delay));
      }
      controller.close();
    },
  });
  return new Response(body, { headers: { "content-type": "text/event-stream" } });
});

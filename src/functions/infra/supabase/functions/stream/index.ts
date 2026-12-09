Deno.serve((req) => {
  const count = Number(new URL(req.url).searchParams.get("count") ?? "3");
  const encoder = new TextEncoder();
  const body = new ReadableStream({
    async start(controller) {
      for (let index = 0; index < count; index++) {
        controller.enqueue(encoder.encode(`id: ${index}\ndata: event ${index}\n\n`));
        await new Promise((resolve) => setTimeout(resolve, 50));
      }
      controller.close();
    },
  });
  return new Response(body, { headers: { "content-type": "text/event-stream" } });
});

// Writes the weekly digest of a project from the tasks the caller sends. The
// Edge Runtime verifies the caller's JWT before the function runs.

interface Task {
  title: string;
  status: string;
  due_on: string | null;
}

interface DigestRequest {
  project: string;
  tasks: Task[];
}

Deno.serve(async (request) => {
  const { project, tasks }: DigestRequest = await request.json();
  if (!project || !Array.isArray(tasks)) {
    return Response.json(
      { message: "Send a project and its tasks" },
      { status: 400 },
    );
  }
  const open = tasks.filter((task) => task.status !== "done");
  const lines = open.map((task) =>
    `- ${task.title} (${task.status}${task.due_on ? `, due ${task.due_on}` : ""})`
  );
  return Response.json({
    subject: `${project}: ${open.length} open of ${tasks.length}`,
    body: lines.join("\n"),
  });
});

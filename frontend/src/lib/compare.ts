// Scheduling for compare mode: cloud parsers run in parallel, local parsers
// (which share this machine's CPU) run one after another so their latencies
// aren't inflated by each other. No relative imports, so `node --test` can
// load this file directly.

export type RunTask = { id: string; execution: 'local' | 'cloud' }

export type RunUpdate<T> =
  | { status: 'running' }
  | { status: 'done'; value: T }
  | { status: 'failed'; error: string; cause: unknown }

/**
 * Run every task and report progress through onUpdate. Resolves when all
 * tasks have settled and never rejects. Once isCancelled() returns true,
 * nothing new starts and no further updates are emitted.
 */
export async function runCompare<T>(
  tasks: readonly RunTask[],
  run: (id: string) => Promise<T>,
  onUpdate: (id: string, update: RunUpdate<T>) => void,
  isCancelled: () => boolean = () => false,
): Promise<void> {
  function emit(id: string, update: RunUpdate<T>) {
    if (!isCancelled()) onUpdate(id, update)
  }

  async function runOne(id: string) {
    if (isCancelled()) return
    emit(id, { status: 'running' })
    try {
      emit(id, { status: 'done', value: await run(id) })
    } catch (error) {
      emit(id, { status: 'failed', error: error instanceof Error ? error.message : String(error), cause: error })
    }
  }

  const cloud = tasks.filter((task) => task.execution === 'cloud').map((task) => runOne(task.id))

  const local = (async () => {
    for (const task of tasks.filter((t) => t.execution === 'local')) {
      if (isCancelled()) return
      await runOne(task.id)
    }
  })()

  await Promise.all([...cloud, local])
}

/* Minimal ARM driver: ask the companion whether it accepts this process.
   Prints a stable, parseable result line. The guard runs lazily (pthread_once)
   on the first call; the second call exercises the cached path. */
#include <stdio.h>

extern int a90_desktop_companion_accepted(void);

int main(void)
{
    int r1 = a90_desktop_companion_accepted();
    int r2 = a90_desktop_companion_accepted();
    printf("RESULT accepted=%d cached=%d\n", r1, r2);
    fflush(stdout);
    return 0;
}

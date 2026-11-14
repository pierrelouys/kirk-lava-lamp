/*
 * Background feeder for the KIRK hardware TRNG.
 *
 * A low-priority user thread repeatedly calls kirk_trng_bulk() (the kernel
 * helper's syscall) and publishes the raw 28-byte records (8-byte counter +
 * 20 random bytes) into a ring buffer.  The render thread never blocks on the
 * coprocessor: it takes records when it needs them (bubble birth, turbulence)
 * and peeks at the newest ones for the on-screen data display.
 *
 * Nothing in this program uses any other source of randomness.
 */
#pragma once
#include <stdint.h>

#define KIRK_REC_BYTES   28
#define KIRK_RND_BYTES   20
#define KIRK_CTR_BYTES    8

struct KirkRecord {
  uint32_t seq;                      /* running draw number since boot of the app */
  uint8_t  counter[KIRK_CTR_BYTES];  /* bytes 0..7 of the KIRK 0x0F response       */
  uint8_t  rnd[KIRK_RND_BYTES];      /* bytes 8..27: the 20 random bytes           */
};

enum KirkState {
  KIRK_STATE_IDLE = 0,    /* not started */
  KIRK_STATE_LIVE,        /* real hardware draws flowing */
  KIRK_STATE_FAILED,      /* the kernel call kept failing */
  KIRK_STATE_DEV_SOFT     /* DEV ONLY: software PRNG (never in release builds) */
};

struct KirkStats {
  volatile uint32_t drawn;       /* records produced                       */
  volatile uint32_t consumed;    /* records taken by the simulation        */
  volatile uint32_t dropped;     /* records skipped because nobody took them */
  volatile uint32_t perSec;      /* measured draws per second (1 s window)  */
  volatile uint32_t usPerDraw;   /* smoothed microseconds per KIRK draw     */
  volatile uint32_t calls;       /* number of bulk kernel calls              */
  volatile uint32_t lastCallUs;  /* duration of most recent bulk call        */
  volatile uint32_t maxCallUs;   /* longest bulk call since worker start     */
  volatile uint32_t lastCallAt;  /* low 32 bits of last call start time (us)  */
  volatile uint32_t lastBatch;   /* records returned by most recent call    */
  volatile int      lastRc;      /* last kernel return code                 */
  volatile int      failures;    /* consecutive failures                    */
  volatile KirkState state;
};

/* Start the worker thread (kcall.prx must already be loaded). 0 on success. */
int  kirkFeedStart(void);
void kirkFeedStop(void);

/* Oldest unread record (FIFO).  Returns false when nothing is waiting. */
bool kirkFeedTake(KirkRecord *out);
/* Newest record, back = 0; back = 1 is the one before, ... (for the HUD). */
bool kirkFeedRecent(int back, KirkRecord *out);

/* Call once per frame from the main thread: refreshes perSec. */
void kirkFeedTick(void);

const KirkStats *kirkFeedStats(void);

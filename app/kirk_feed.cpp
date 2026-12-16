#include "kirk_feed.h"
#include "config.h"
#include "kirk-trng.h"
#include "psp-log.h"
#include "perf.h"

#include <pspkernel.h>
#include <string.h>

#define RING     128u           /* power of two */
/* The lamp only needs a handful of records per second; the HUD stream looks live at ~100/s.
 * Hammering the chip (measured: 1000+/s) steals frame time, so the feed is deliberately throttled.
 * Override with -DKIRK_FEED_BURST=.. -DKIRK_FEED_SLEEP_US=.. */
#ifndef KIRK_FEED_BURST
#define KIRK_FEED_BURST 4
#endif
#ifndef KIRK_FEED_SLEEP_US
#define KIRK_FEED_SLEEP_US 40000
#endif
#define BURST    ((unsigned)KIRK_FEED_BURST)   /* draws per kernel call (kernel limit is 1024) */
#define SLEEP_US KIRK_FEED_SLEEP_US

static KirkRecord        g_ring[RING];
static volatile uint32_t g_wr = 0;     /* next sequence number to be written (== count published) */
static uint32_t          g_rd = 0;     /* next sequence number the simulation will take */
static KirkStats         g_st;
static volatile int      g_stop = 0;
static SceUID            g_thread = -1;
static unsigned char     g_burst[BURST * KIRK_REC_BYTES] __attribute__((aligned(64)));

#ifdef KIRK_LAVA_DEV_SOFT_RNG
static uint32_t g_x = 123456789u, g_y = 362436069u, g_z = 521288629u, g_w = 88675123u;
static uint32_t softNext(void) {
  uint32_t t = g_x ^ (g_x << 11); g_x = g_y; g_y = g_z; g_z = g_w;
  return g_w = g_w ^ (g_w >> 19) ^ t ^ (t >> 8);
}
#endif


static void publish(unsigned got) {
  uint32_t wr = g_wr;
  for (unsigned i = 0; i < got; ++i) {
    KirkRecord *r = &g_ring[(wr + i) & (RING - 1)];
    const unsigned char *src = g_burst + i * KIRK_REC_BYTES;
    memcpy(r->counter, src, KIRK_CTR_BYTES);
    memcpy(r->rnd, src + KIRK_CTR_BYTES, KIRK_RND_BYTES);
    r->seq = wr + i;
  }
  __sync_synchronize();
  g_wr = wr + got;
  g_st.drawn = g_wr;
}

static int feedThread(SceSize, void *) {
  uint32_t ema = 0;
  while (!g_stop) {
#ifdef KIRK_LAVA_DEV_SOFT_RNG
    if (g_st.state == KIRK_STATE_DEV_SOFT) {
      for (unsigned i = 0; i < BURST; ++i)
        for (unsigned k = 0; k < KIRK_REC_BYTES; k += 4) {
          uint32_t v = softNext(); memcpy(g_burst + i * KIRK_REC_BYTES + k, &v, 4);
        }
      publish(BURST);
      sceKernelDelayThread(SLEEP_US * 3);
      continue;
    }
#endif
#ifdef KIRK_LAVA_NO_KIRK
    break;   /* unreachable: the state is DEV_SOFT from the start and KIRK is never called */
#else
    unsigned long long t0 = sceKernelGetSystemTimeWide();
    int rc = kirk_trng_bulk(g_burst, BURST);
    unsigned long long t1 = sceKernelGetSystemTimeWide();
    g_st.lastRc = rc;
    perfKirk((unsigned)(t1 - t0), rc);
    if (rc <= 0) {
      g_st.failures++;
      if (g_st.failures == 1)
        pspLogWrite("FEED: kirk_trng_bulk failed rc=%d (0x%08X)", rc, (unsigned)rc);
      if (g_st.failures >= 20) {
#ifdef KIRK_LAVA_DEV_SOFT_RNG
        pspLogWrite("FEED: DEV BUILD -> switching to SOFTWARE PRNG (not KIRK!)");
        g_st.state = KIRK_STATE_DEV_SOFT;
        continue;
#else
        g_st.state = KIRK_STATE_FAILED;
        pspLogWrite("FEED: KIRK kept failing; giving up (no software fallback by design)");
        break;
#endif
      }
      sceKernelDelayThread(100000);
      continue;
    }
    g_st.failures = 0;
    unsigned got = (unsigned)rc;
    unsigned per = (unsigned)((t1 - t0) / got);
    ema = ema ? (ema * 7 + per) / 8 : per;
    g_st.usPerDraw = ema;
    publish(got);
    sceKernelDelayThread(SLEEP_US);
#endif
  }
  return 0;
}

int kirkFeedStart(void) {
  memset((void *)&g_st, 0, sizeof(g_st));
#ifdef KIRK_LAVA_NO_KIRK
  g_st.state = KIRK_STATE_DEV_SOFT;
#else
  g_st.state = KIRK_STATE_LIVE;
#endif
  g_wr = 0; g_rd = 0; g_stop = 0;
  g_thread = sceKernelCreateThread("kirk_feed", feedThread, 0x30, 0x4000, PSP_THREAD_ATTR_USER, NULL);
  if (g_thread < 0) {
    pspLogWrite("FEED: cannot create worker thread: 0x%08X", (unsigned)g_thread);
    g_st.state = KIRK_STATE_FAILED;
    return g_thread;
  }
  int rc = sceKernelStartThread(g_thread, 0, NULL);
  if (rc < 0) {
    pspLogWrite("FEED: cannot start worker thread: 0x%08X", (unsigned)rc);
    g_st.state = KIRK_STATE_FAILED;
    return rc;
  }
  perfThread(g_thread, "kirk_feed");
  return 0;
}

void kirkFeedStop(void) {
  g_stop = 1;
  if (g_thread >= 0) {
    sceKernelWaitThreadEnd(g_thread, NULL);
    sceKernelDeleteThread(g_thread);
    g_thread = -1;
  }
}

bool kirkFeedTake(KirkRecord *out) {
  uint32_t wr = g_wr;
  if (wr - g_rd > RING - 2 * BURST) {           /* fell behind: skip to a safe distance */
    g_rd = wr - RING / 2;
  }
  if (g_rd == wr) return false;
  *out = g_ring[g_rd & (RING - 1)];
  g_rd++;
  return true;
}

bool kirkFeedRecent(int back, KirkRecord *out) {
  uint32_t wr = g_wr;
  if (back < 0 || (uint32_t)back >= wr || (uint32_t)back > RING - 2 * BURST) return false;
  *out = g_ring[(wr - 1 - (uint32_t)back) & (RING - 1)];
  return true;
}

void kirkFeedTick(void) {
  static unsigned long long lastT = 0;
  static uint32_t lastDrawn = 0;
  unsigned long long now = sceKernelGetSystemTimeWide();
  if (lastT == 0) { lastT = now; lastDrawn = g_wr; return; }
  if (now - lastT >= 1000000ULL) {
    uint32_t d = g_wr;
    g_st.perSec = (uint32_t)(((unsigned long long)(d - lastDrawn) * 1000000ULL) / (now - lastT));
    lastDrawn = d; lastT = now;
  }
}

const KirkStats *kirkFeedStats(void) { return &g_st; }

#include "kirk_feed.h"
#include "config.h"
#include "kirk-trng.h"
#include "psp-log.h"
#include "diag_state.h"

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


/*
 * Runs inside the existing KIRK worker (no extra thread or kernel imports).
 * A once-per-second heartbeat snapshots the main thread's last entered stage.
 * If that stage has not changed for 500 ms, it is explicitly called stalled.
 */
static void logMainHeartbeat(uint32_t now_low, uint32_t call_no) {
  static uint32_t last_heartbeat_us = 0;
  if (last_heartbeat_us == 0) {
    last_heartbeat_us = now_low;
    return;
  }
  if ((uint32_t)(now_low - last_heartbeat_us) < 1000000u) return;
  last_heartbeat_us = now_low;

  uint32_t seq1 = g_diag_main_seq;
  __sync_synchronize();
  uint32_t frame = g_diag_main_frame;
  uint32_t stage = g_diag_main_stage;
  uint32_t detail = g_diag_main_detail;
  uint32_t since = g_diag_main_stage_since_us;
  uint32_t line = g_diag_main_line;
  const char *file = g_diag_main_file;
  __sync_synchronize();
  uint32_t seq2 = g_diag_main_seq;

  uint32_t age_us = (uint32_t)(now_low - since);
  const char *stage_name = diagStageName(stage);
  const char *file_name = file ? file : "?";
  const char *status = (seq1 == seq2 && !(seq1 & 1u) && age_us >= 500000u)
                         ? "WATCHDOG: MAIN_STALLED" : "HEARTBEAT: MAIN_PROGRESS";
  pspLogWrite("%s frame=%u stage=%s detail=%u source=%s:%u stage_age_us=%u snapshot_seq=%u/%u feed_call=%u feed_wr=%u consumed=%u dropped=%u failures=%d state=%d",
              status, (unsigned)frame, stage_name, (unsigned)detail, file_name,
              (unsigned)line, (unsigned)age_us, (unsigned)seq1, (unsigned)seq2,
              (unsigned)call_no, (unsigned)g_wr, (unsigned)g_st.consumed,
              (unsigned)g_st.dropped, g_st.failures, (int)g_st.state);
}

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
  uint32_t call_no = 0;
  pspLogWrite("FEED: worker entry burst=%u sleep_us=%u ring=%u stack_requested=0x4000", BURST, SLEEP_US, RING);
  while (!g_stop) {
    unsigned got = 0;
    logMainHeartbeat((uint32_t)sceKernelGetSystemTimeWide(), call_no);
#ifdef KIRK_LAVA_DEV_SOFT_RNG
    if (g_st.state == KIRK_STATE_DEV_SOFT) {
      for (unsigned i = 0; i < BURST; ++i)
        for (unsigned k = 0; k < KIRK_REC_BYTES; k += 4) {
          uint32_t v = softNext(); memcpy(g_burst + i * KIRK_REC_BYTES + k, &v, 4);
        }
      got = BURST;
      publish(got);
      sceKernelDelayThread(SLEEP_US * 3);
      continue;
    }
#endif
    unsigned long long t0 = sceKernelGetSystemTimeWide();
    unsigned long long t1;
    int rc;
    ++call_no;
    g_st.calls = call_no;
    g_st.lastCallAt = (uint32_t)t0;
    if (call_no <= 5u || (call_no % 25u) == 0u)
      pspLogWrite("FEED: bulk begin call=%u count=%u buffer=%p", call_no, BURST, (void *)g_burst);
    rc = kirk_trng_bulk(g_burst, BURST);
    t1 = sceKernelGetSystemTimeWide();
    logMainHeartbeat((uint32_t)t1, call_no);
    g_st.lastCallUs = (uint32_t)(t1 - t0);
    if (g_st.lastCallUs > g_st.maxCallUs) g_st.maxCallUs = g_st.lastCallUs;
    g_st.lastRc = rc;
    g_st.lastBatch = (rc > 0) ? (uint32_t)rc : 0u;
    if (call_no <= 5u || (call_no % 25u) == 0u || rc <= 0 || (t1 - t0) > 250000ULL)
      pspLogWrite("FEED: bulk end call=%u rc=%d (0x%08X) elapsed_us=%llu returned=%d", call_no, rc, (unsigned)rc, t1 - t0, rc > 0 ? rc : 0);
    if (rc <= 0) {
      g_st.failures++;
      pspLogWrite("FEED: kirk_trng_bulk failed rc=%d (0x%08X), consecutive=%d", rc, (unsigned)rc, g_st.failures);
      if (g_st.failures >= 20) {
#ifdef KIRK_LAVA_DEV_SOFT_RNG
        pspLogWrite("FEED: DEV BUILD -> switching to SOFTWARE PRNG (not KIRK!)");
        g_st.state = KIRK_STATE_DEV_SOFT;
        continue;
#else
        g_st.state = KIRK_STATE_FAILED;
        pspLogWrite("FEED: giving up; the lamp will have no entropy (no software fallback by design)");
        break;
#endif
      }
      sceKernelDelayThread(100000);
      continue;
    }
    g_st.failures = 0;
    got = (unsigned)rc;
    unsigned per = (unsigned)((t1 - t0) / got);
    ema = ema ? (ema * 7 + per) / 8 : per;
    g_st.usPerDraw = ema;
    publish(got);
    sceKernelDelayThread(SLEEP_US);
  }
  pspLogWrite("FEED: worker exit stop=%d calls=%u drawn=%u consumed=%u dropped=%u state=%d last_rc=%d",
              g_stop, (unsigned)g_st.calls, (unsigned)g_st.drawn, (unsigned)g_st.consumed,
              (unsigned)g_st.dropped, (int)g_st.state, g_st.lastRc);
  return 0;
}

int kirkFeedStart(void) {
  pspLogWrite("FEED: start requested");
  memset((void *)&g_st, 0, sizeof(g_st));
  g_st.state = KIRK_STATE_LIVE;
  g_wr = 0; g_rd = 0; g_stop = 0;
  g_thread = sceKernelCreateThread("kirk_feed", feedThread, 0x30, 0x4000, PSP_THREAD_ATTR_USER, NULL);
  if (g_thread < 0) {
    pspLogWrite("FEED: sceKernelCreateThread failed 0x%08X", (unsigned)g_thread);
    g_st.state = KIRK_STATE_FAILED;
    return g_thread;
  }
  pspLogWrite("FEED: sceKernelCreateThread ok uid=%d", (int)g_thread);
  int rc = sceKernelStartThread(g_thread, 0, NULL);
  pspLogWrite("FEED: sceKernelStartThread uid=%d rc=%d (0x%08X)", (int)g_thread, rc, (unsigned)rc);
  if (rc < 0) {
    pspLogWrite("FEED: sceKernelStartThread failed 0x%08X", (unsigned)rc);
    g_st.state = KIRK_STATE_FAILED;
    return rc;
  }
  pspLogWrite("FEED: worker thread started (burst=%u, ring=%u)", BURST, RING);
  return 0;
}

void kirkFeedStop(void) {
  pspLogWrite("FEED: stop requested uid=%d", (int)g_thread);
  g_stop = 1;
  if (g_thread >= 0) {
    int wait_rc = sceKernelWaitThreadEnd(g_thread, NULL);
    pspLogWrite("FEED: wait-thread-end uid=%d rc=%d (0x%08X)", (int)g_thread, wait_rc, (unsigned)wait_rc);
    int delete_rc = sceKernelDeleteThread(g_thread);
    pspLogWrite("FEED: delete-thread uid=%d rc=%d (0x%08X)", (int)g_thread, delete_rc, (unsigned)delete_rc);
    g_thread = -1;
  }
  pspLogWrite("FEED: stop complete");
}

bool kirkFeedTake(KirkRecord *out) {
  uint32_t wr = g_wr;
  if (wr - g_rd > RING - 2 * BURST) {           /* fell behind: skip to a safe distance */
    uint32_t nr = wr - RING / 2;
    uint32_t skipped = nr - g_rd;
    g_st.dropped += skipped;
    g_rd = nr;
    pspLogWrite("FEED: ring overrun skipped=%u wr=%u rd=%u", (unsigned)skipped, (unsigned)wr, (unsigned)g_rd);
  }
  if (g_rd == wr) return false;
  *out = g_ring[g_rd & (RING - 1)];
  g_rd++;
  g_st.consumed++;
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

import test from 'node:test';
import assert from 'node:assert/strict';
import {
  GOOGLE_ADS_TAG_ID, shouldLoadTag, signupTarget, loadGoogleAds, trackSignUp,
} from '../src/lib/googleAds.ts';

const live = (over = {}) => ({ prod: true, hostname: 'work.saker.llc', tagId: 'AW-18623294036', ...over });

function fakeWindow(hostname = 'work.saker.llc') {
  const appended = [];
  return {
    appended,
    location: { hostname },
    navigator: {},
    document: {
      createElement: () => ({}),
      head: { appendChild: (el) => appended.push(el) },
    },
  };
}

const calls = (win) => win.dataLayer.map((args) => Array.from(args));

test('the tag is Saker\'s Google Ads account by default', () => {
  assert.equal(GOOGLE_ADS_TAG_ID, 'AW-18623294036');
});

test('the tag loads only on Saker\'s public sites in production', () => {
  assert.equal(shouldLoadTag(live()), true);
  assert.equal(shouldLoadTag(live({ hostname: 'saker.llc' })), true);
  assert.equal(shouldLoadTag(live({ hostname: 'www.saker.llc' })), true);
  assert.equal(shouldLoadTag(live({ prod: false })), false);
  assert.equal(shouldLoadTag(live({ hostname: 'localhost' })), false);
  assert.equal(shouldLoadTag(live({ hostname: 'tauri.localhost' })), false);
  assert.equal(shouldLoadTag(live({ hostname: 'code.saker.llc' })), false);
  assert.equal(shouldLoadTag(live({ hostname: 'saker.llc.attacker.test' })), false);
});

test('the tag respects Global Privacy Control, Do Not Track and an "off" setting', () => {
  assert.equal(shouldLoadTag(live({ globalPrivacyControl: true })), false);
  assert.equal(shouldLoadTag(live({ doNotTrack: '1' })), false);
  assert.equal(shouldLoadTag(live({ tagId: 'off' })), false);
  assert.equal(shouldLoadTag(live({ tagId: 'G-ABC123' })), false);
});

test('the sign-up conversion needs a valid tag and label', () => {
  assert.equal(signupTarget('AW-18623294036', 'AbC_12-xyz'), 'AW-18623294036/AbC_12-xyz');
  assert.equal(signupTarget('AW-18623294036', ''), null);
  assert.equal(signupTarget('AW-18623294036', 'bad label"'), null);
  assert.equal(signupTarget('off', 'AbC_12-xyz'), null);
});

test('loading sets consent defaults, configures the account and adds Google\'s script once', () => {
  const win = fakeWindow();
  assert.equal(loadGoogleAds(win, live()), true);
  assert.equal(loadGoogleAds(win, live()), true);
  assert.equal(win.appended.length, 1);
  assert.equal(win.appended[0].async, true);
  assert.equal(win.appended[0].src, 'https://www.googletagmanager.com/gtag/js?id=AW-18623294036');
  const sent = calls(win);
  const [denied, granted] = sent.filter((c) => c[0] === 'consent');
  assert.equal(denied[2].ad_storage, 'denied');
  assert.ok(denied[2].region.includes('DE') && denied[2].region.includes('GB'));
  assert.equal(granted[2].ad_storage, 'granted');
  assert.equal(granted[2].region, undefined);
  assert.deepEqual(sent.find((c) => c[0] === 'config'), ['config', 'AW-18623294036']);
});

test('nothing loads when the page may not load the tag', async () => {
  const win = fakeWindow('localhost');
  assert.equal(loadGoogleAds(win, live({ hostname: 'localhost' })), false);
  assert.equal(win.dataLayer, undefined);
  assert.equal(win.appended.length, 0);
  assert.equal(await trackSignUp(win, live({ hostname: 'localhost' }), 'AbC_12-xyz', 0), false);
});

test('a sign-up sends one conversion to the sign-up action', async () => {
  const win = fakeWindow();
  const sent = trackSignUp(win, live(), 'AbC_12-xyz', 50);
  const conversions = calls(win).filter((c) => c[0] === 'event');
  assert.equal(conversions.length, 1);
  const [name, kind, params] = conversions[0];
  assert.equal(name, 'event');
  assert.equal(kind, 'conversion');
  assert.equal(params.send_to, 'AW-18623294036/AbC_12-xyz');
  params.event_callback(); // Google's tag confirms it took the conversion
  assert.equal(await sent, true);
});

test('a blocked or slow tag never holds the page past the wait', async () => {
  const win = fakeWindow();
  const started = Date.now();
  assert.equal(await trackSignUp(win, live(), 'AbC_12-xyz', 30), true);
  assert.ok(Date.now() - started < 1000);
});

test('without a sign-up label nothing is sent', async () => {
  const win = fakeWindow();
  assert.equal(await trackSignUp(win, live(), '', 0), false);
  assert.equal(win.dataLayer, undefined);
});

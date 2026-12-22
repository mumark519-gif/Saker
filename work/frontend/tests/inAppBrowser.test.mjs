import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { inAppBrowser, openInChromeLink } from '../src/lib/inAppBrowser.ts';

// Real visitors' browsers from Saker's sign-in logs (Dec 2026): Google refused every one of the in-app ones.
const FACEBOOK = 'Mozilla/5.0 (Linux; Android 14; Infinix X6532C Build/UP1A.231005.007) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/159.0.8154.107 Mobile Safari/537.36 [FB_IAB/FB4A;FBAV/588.0.0.42.55;IABMV/1;]';
const INSTAGRAM = 'Mozilla/5.0 (Linux; Android 16; Infinix X6853 Build/BP2A.250605.031.A3; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/159.0.8154.107 Mobile Safari/537.36 Instagram 456.1.0.56.78 Android (36/16; 480dpi; 1080x2436; INFINIX/Infinix; Infinix X6853; Infinix-X6853; mt6789; en_US; 1117930813; IABMV/1)';
const ANDROID_WEBVIEW = 'Mozilla/5.0 (Linux; Android 11; TECNO KF8 Build/RP1A.200720.011; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/159.0.8154.107 Mobile Safari/537.36';
const IOS_APP = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148';

const ANDROID_CHROME = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Mobile Safari/537.36';
const SAMSUNG = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/31.0 Chrome/148.0.0.0 Mobile Safari/537.36';
const IOS_SAFARI = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1';
const IOS_CHROME = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/159.0.0.0 Mobile/15E148 Safari/604.1';
const WINDOWS_EDGE = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36 Edg/159.0.0.0';

test('apps whose built-in browsers Google refuses are spotted by name', () => {
  assert.equal(inAppBrowser(FACEBOOK), 'Facebook');
  assert.equal(inAppBrowser(INSTAGRAM), 'Instagram');
  assert.equal(inAppBrowser(ANDROID_WEBVIEW), 'this app');
  assert.equal(inAppBrowser(IOS_APP), 'this app');
});

test('real browsers keep Continue with Google', () => {
  for (const ua of [ANDROID_CHROME, SAMSUNG, IOS_SAFARI, IOS_CHROME, WINDOWS_EDGE, '']) assert.equal(inAppBrowser(ua), null, ua);
});

test('on Android the page reopens in Chrome; elsewhere there is no such link', () => {
  const link = openInChromeLink(INSTAGRAM, 'https://work.saker.llc/#/?start=google');
  assert.equal(link, 'intent://work.saker.llc/#Intent;scheme=https;package=com.android.chrome;S.browser_fallback_url=https%3A%2F%2Fwork.saker.llc%2F;end');
  assert.equal(openInChromeLink(IOS_APP, 'https://work.saker.llc/'), null);
  assert.equal(openInChromeLink(INSTAGRAM, 'http://localhost:5173/'), null);
});

test('the sign-in screen sends in-app visitors to their browser instead of Google', () => {
  const source = readFileSync(new URL('../src/components/AuthScreen.tsx', import.meta.url), 'utf8');
  assert.match(source, /inAppBrowser\(navigator\.userAgent\)/);
  assert.match(source, /Open in Chrome to use Google/);
  assert.match(source, /a\.start === "google" && inApp/);
});

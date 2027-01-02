// Must have (#4304): the seeded Tackle Slashers is marked on the list and on its own page, and the switch on
// Edit doctrine marks another. Each test leaves the doctrines as it found them.

import { assert, test } from '../harness.mjs'

const SDE = { needs_sde: true }

const shot = async (page, name) => {
    if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/${name}.png` })
}

const tile = (page, name) => page.locator('.doctrine-tile', { hasText: name })
const fits_page = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)

for (const width of ['desktop', 'phone']) {
    test(`a must-have doctrine is marked on its card and its page @${width}`, async ({ visit }) => {
        const { page } = await visit('member', '/ships/doctrines/?tab=home', { width, expect_status: 200 })
        const marked = tile(page, 'Tackle Slashers')
        const tag = marked.locator('.doctrine-tile__must-have')
        assert.equal(await tag.innerText(), 'Must have')
        assert.equal(await tile(page, 'Rail Links').locator('.doctrine-tile__must-have').count(), 0)

        // In the card's top right corner, inside it.
        const { card, corner } = await marked.evaluate((el) => {
            const box = (node) => { const { top, right, left } = node.getBoundingClientRect(); return { top, right, left } }
            return { card: box(el), corner: box(el.querySelector('.doctrine-tile__must-have')) }
        })
        assert.ok(Math.abs(card.top - corner.top) <= 1 && Math.abs(card.right - corner.right) <= 1 && corner.left > card.left, JSON.stringify({ card, corner }))
        assert.ok(await fits_page(page), 'the page scrolls sideways')
        await shot(page, `must-have-list-${width}`)

        // The tag is not in the way of the card's link.
        await tag.click({ force: true })
        await page.getByRole('heading', { name: 'Tackle Slashers', level: 1 }).waitFor()
        await page.locator('.page-title__marks').getByText('Must have', { exact: true }).waitFor()
        assert.ok(await fits_page(page), 'the page scrolls sideways')
        await shot(page, `must-have-doctrine-${width}`)
    }, SDE)
}

test('an admin turns Must have on and off on Edit doctrine', async ({ visit }) => {
    const { page: list } = await visit('admin', '/ships/doctrines/?tab=home', { width: 'phone', expect_status: 200 })
    const id = (await tile(list, 'Rail Links').getByRole('link').getAttribute('href')).match(/doctrines\/(\d+)/)[1]

    for (const on of [true, false]) {
        const { page } = await visit('admin', `/ships/doctrines/edit/${id}/`, { width: 'phone', expect_status: 200 })
        const must_have = page.getByRole('checkbox', { name: /^Must have/ })
        assert.equal(await must_have.isChecked(), !on)
        const bar = page.locator('.doctrine-bar')
        await page.locator('#doctrine-form').getByText('Must have', { exact: true }).click()
        assert.match(await bar.innerText(), /: 1\b/)
        if (on) await shot(page, 'must-have-editor-phone')
        await bar.getByRole('button', { name: 'Review and send' }).click()
        const review = page.locator('#doctrine-review')
        await review.locator('.doctrine-review__row').first().waitFor()
        assert.deepEqual(await review.locator('.doctrine-review__row').allInnerTexts().then((rows) => rows.map((row) => row.replace(/\s+/g, ' ').trim())), [`Must have ${on ? 'On' : 'Off'}`])
        const reloaded = page.waitForEvent('load')
        await review.getByRole('button', { name: 'Save now' }).click()
        await reloaded
        const { page: after } = await visit('member', '/ships/doctrines/?tab=home', { width: 'phone', expect_status: 200 })
        assert.equal(await tile(after, 'Rail Links').locator('.doctrine-tile__must-have').count(), on ? 1 : 0)
    }
}, SDE)

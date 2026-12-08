export default async function run(page, ui) {
    const sheets = await page.evaluate(() => Array.from(document.styleSheets).map((sheet) => ({
        href: sheet.href,
        rules: (() => { try { return sheet.cssRules.length; } catch { return "blocked"; } })(),
    })));
    const sample = await page.evaluate(() => {
        const button = document.querySelector(".ovf-button");
        if (!button) return "no .ovf-button";
        const style = getComputedStyle(button);
        return { background: style.backgroundColor, radius: style.borderRadius, font: style.fontFamily };
    });
    const rail = await page.evaluate(() => {
        const node = document.querySelector(".ovf-rail");
        if (!node) return "no rail";
        const style = getComputedStyle(node);
        return { width: style.width, display: style.display, background: style.backgroundColor };
    });
    return { sheets, sample, rail };
}

"""Browser-level check that role sessions stay isolated between tabs."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright


BASE_URL = "http://127.0.0.1:8080"
DEMO_PASSWORD = "HSBIDemo!2026"
SAMPLE_PROFILE_IMAGE = (
    Path(__file__).resolve().parents[2]
    / "backend" / "sample_datas" / "pictures" / "profiles" / "demo-profile-02.png"
)


def sign_in(page, email, password=DEMO_PASSWORD):
    page.goto(BASE_URL, wait_until="domcontentloaded")
    page.locator('input[type="email"]').fill(email)
    page.locator('input[type="password"]').fill(password)
    page.get_by_role("button", name="Sign in").click()
    expect(page.get_by_role("heading", name="Welcome", exact=False)).to_be_visible(timeout=30_000)
    expect(page.locator(".dashboard-hero")).to_have_css("background-color", "rgb(20, 59, 50)")
    expect(page.locator(".metric-grid")).to_have_css("display", "grid", timeout=30_000)
    expect(page.locator(".sidebar-nav")).to_have_css("overflow-y", "auto")
    expect(page.locator(".workspace")).to_have_css("display", "flex")


def visible(page, label):
    return page.get_by_text(label, exact=True).count() > 0


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000})

        manager = context.new_page()
        student = context.new_page()
        lab_technician = context.new_page()
        maintenance = context.new_page()

        sign_in(manager, "manager@demo.example", "ManagerPass123!")
        expect(manager.get_by_text("Users", exact=True)).to_be_visible()

        sign_in(student, "hannah.mueller@student.demo.example")
        expect(student.get_by_text("My loans", exact=True)).to_be_visible()
        assert not visible(student, "Users")
        assert not visible(student, "Students")

        # Logging in as a student in another tab must not replace the manager token.
        manager.reload(wait_until="domcontentloaded")
        expect(manager.get_by_text("Users", exact=True)).to_be_visible(timeout=30_000)
        assert not visible(manager, "My loans")

        student.get_by_text("Equipment", exact=True).click()
        expect(student.get_by_text("Reserve", exact=True).first).to_be_visible(timeout=30_000)
        expect(student.locator(".catalogue-grid")).to_have_css("display", "grid")
        assert student.get_by_text("Unit #", exact=False).count() == 0

        # Exercise the profile photo picker and upload flow.
        student.get_by_role("button", name="My profile").click()
        student.get_by_role("button", name="Change photo").click()
        dialog = student.locator(".q-dialog")
        dialog.locator('input[type="file"]').set_input_files(str(SAMPLE_PROFILE_IMAGE))
        expect(dialog.get_by_role("status")).to_have_text(SAMPLE_PROFILE_IMAGE.name)
        expect(dialog.get_by_role("img")).to_be_visible()
        expect(dialog.get_by_role("button", name="Confirm upload")).to_be_enabled()
        expect(dialog).to_be_visible()
        dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).not_to_be_visible()
        student.get_by_role("button", name="Change photo").click()
        dialog.locator('input[type="file"]').set_input_files(str(SAMPLE_PROFILE_IMAGE))
        dialog.get_by_role("button", name="Confirm upload").click()
        # The helper closes the dialog only after the backend accepts the image.
        expect(dialog).not_to_be_visible(timeout=30_000)
        student.reload(wait_until="domcontentloaded")
        student.get_by_role("button", name="My profile").click()
        uploaded_photo = student.get_by_role("img", name="Profile photo")
        expect(uploaded_photo).to_be_visible(timeout=30_000)

        sign_in(lab_technician, "anna.mueller@lab.demo.example")
        expect(lab_technician.get_by_text("Students", exact=True)).to_be_visible()
        expect(lab_technician.get_by_text("Reservations", exact=True)).to_be_visible()
        assert not visible(lab_technician, "Users")

        sign_in(maintenance, "lea.mueller@maintenance.demo.example")
        expect(maintenance.get_by_text("Repairs", exact=True)).to_be_visible()
        assert not visible(maintenance, "Reservations")
        assert not visible(maintenance, "Fines")
        assert not visible(maintenance, "Users")

        # A final reload must preserve each tab's own role.
        student.reload(wait_until="domcontentloaded")
        expect(student.get_by_text("My loans", exact=True)).to_be_visible(timeout=30_000)
        manager.reload(wait_until="domcontentloaded")
        expect(manager.get_by_text("Users", exact=True)).to_be_visible(timeout=30_000)

        context.close()
        browser.close()


if __name__ == "__main__":
    main()

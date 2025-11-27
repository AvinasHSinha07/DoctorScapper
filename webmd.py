import sys
import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, Checkbutton, BooleanVar
import threading
import json
import time
import random
import os
import re
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementClickInterceptedException

class WebMDDesktopApp:
    def __init__(self, root):
        self.root = root
        self.root.title("WebMD Doctor Scraper")
        self.root.geometry("850x750")

        # --- UI ELEMENTS ---
        header = tk.Label(root, text="WebMD Batch Doctor Scraper", font=("Segoe UI", 16, "bold"))
        header.pack(pady=15)

        # Input File Section
        input_frame = tk.Frame(root)
        input_frame.pack(pady=5, padx=15, fill='x')
        tk.Label(input_frame, text="Input File (.txt):", width=15, anchor='w', font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.entry_input = tk.Entry(input_frame)
        self.entry_input.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(input_frame, text="Browse", command=self.select_input).pack(side=tk.LEFT)

        # Output Folder Section
        output_frame = tk.Frame(root)
        output_frame.pack(pady=5, padx=15, fill='x')
        tk.Label(output_frame, text="Output Folder:", width=15, anchor='w', font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.entry_output = tk.Entry(output_frame)
        self.entry_output.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(output_frame, text="Browse", command=self.select_output).pack(side=tk.LEFT)

        # Options Section
        options_frame = tk.Frame(root)
        options_frame.pack(pady=10)
        
        self.headless_var = BooleanVar(value=True)  # Default to True for convenience
        chk_headless = Checkbutton(options_frame, text="Headless Mode (Recommended)", 
                                   variable=self.headless_var, font=("Segoe UI", 10))
        chk_headless.pack(side=tk.LEFT, padx=10)

        # Start Button
        self.btn_start = tk.Button(root, text="START PROCESSING", bg="#28a745", fg="white", 
                                   font=("Segoe UI", 11, "bold"), padx=20, pady=5, command=self.start_thread)
        self.btn_start.pack(pady=10)

        # Logging Area
        self.log_area = scrolledtext.ScrolledText(root, width=95, height=22, state='disabled', font=("Consolas", 9))
        self.log_area.pack(pady=10, padx=15)

        # Internal State
        self.is_running = False

    # ---------- GUI helpers ----------

    def log(self, msg):
        """Updates the log window in the GUI thread safe"""
        self.log_area.config(state='normal')
        self.log_area.insert(tk.END, f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        self.log_area.see(tk.END)
        self.log_area.config(state='disabled')
        self.root.update_idletasks()

    def select_input(self):
        file = filedialog.askopenfilename(filetypes=[("Text Files", "*.txt")])
        if file:
            self.entry_input.delete(0, tk.END)
            self.entry_input.insert(0, file)

    def select_output(self):
        folder = filedialog.askdirectory()
        if folder:
            self.entry_output.delete(0, tk.END)
            self.entry_output.insert(0, folder)

    def start_thread(self):
        if not self.is_running:
            input_file = self.entry_input.get()
            output_folder = self.entry_output.get()

            if not input_file or not output_folder:
                messagebox.showerror("Error", "Please select input file and output folder")
                return

            self.is_running = True
            self.btn_start.config(state='disabled', text="Running...", bg="#6c757d")
            threading.Thread(target=self.run_process, args=(input_file, output_folder), daemon=True).start()

    # ---------- Selenium helpers ----------

    def safe_click(self, driver, element):
        """Forces a click using JS if standard click fails"""
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
            time.sleep(0.3)
            element.click()
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", element)
            except:
                pass

    def human_type(self, element, text):
        """
        DIRECT input (no character-by-character typing).
        Clears the field and sends the whole string once.
        """
        try:
            try:
                element.click()
            except:
                pass

            try:
                element.clear()
            except:
                element.send_keys(Keys.CONTROL, "a")
                element.send_keys(Keys.DELETE)

            element.send_keys(text)
        except Exception:
            try:
                element.send_keys(text)
            except:
                pass

    def clean_ui_obstacles(self, driver):
        """Detects and closes Popups, Cookies, and Overlays"""
        try:
            # 1. Accept Cookies (OneTrust / Onetrust)
            try:
                cookie_btn = driver.find_element(By.ID, "onetrust-accept-btn-handler")
                driver.execute_script("arguments[0].click();", cookie_btn)
                time.sleep(0.5)
            except:
                pass

            # 2. Close Newsletter/Survey Popups
            overlays = driver.find_elements(
                By.CSS_SELECTOR,
                "button[class*='close'], .modal-close, .webmd-modal__close, [aria-label='Close']"
            )
            for overlay in overlays:
                if overlay.is_displayed():
                    driver.execute_script("arguments[0].click();", overlay)
                    time.sleep(0.5)
        except:
            pass

    def check_cloudflare(self, driver):
        """Checks for block and pauses"""
        if "blocked" in driver.title.lower() or "access denied" in driver.title.lower() or "challenge" in driver.current_url:
            print('\a')
            self.log("⚠️ CLOUDFLARE BLOCK DETECTED!")
            messagebox.showwarning(
                "Blocked",
                "Cloudflare Block Detected.\n1. Go to Chrome.\n2. Solve CAPTCHA.\n3. Click OK here."
            )
            self.log("Resuming...")
            return True
        return False

    # ---------- Name parsing helper ----------

    def extract_last_name(self, full_name: str) -> str:
        """
        Extract last name from strings like:
        'Dr. Deborah Nehama Platek, MD' -> 'platek'
        'Deborah N Platek' -> 'platek'
        """
        if not full_name:
            return ""

        name = full_name.strip()

        # Remove title at start: Dr. / Doctor
        name = re.sub(r'^(Dr\.?|Doctor)\s+', '', name, flags=re.IGNORECASE)

        # Take part before first comma (strip credentials like ', MD')
        name = name.split(',')[0].strip()

        # Last word of that chunk is usually the surname
        parts = name.split()
        if not parts:
            return ""
        return parts[-1].lower()

    # ---------- CORE SCRAPING LOGIC ----------

    def scrape_doctor(self, driver, doctor_name, city, state, specialty):
        data = {"doctor_name": doctor_name, "status": "Failed", "details": {}}
        target_last_name = self.extract_last_name(doctor_name)

        try:
            # Step 1: Go to WebMD
            driver.get("https://doctor.webmd.com/")
            time.sleep(2)
            self.clean_ui_obstacles(driver)
            self.check_cloudflare(driver)

            # Step 2: Search Input for Doctor Name, Location, and Specialty
            search_input = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.ID, "searchkeywords_desktop"))
            )
            self.human_type(search_input, f"{doctor_name}, {specialty}, {city}, {state}")
            search_input.send_keys(Keys.RETURN)
            time.sleep(2)

            # Step 3: Wait for results or 'no results' indicators
            try:
                WebDriverWait(driver, 10).until(
                    lambda d: d.find_elements(By.CSS_SELECTOR, "li.basic") or
                              "0 results" in d.page_source.lower() or
                              "found nothing" in d.page_source.lower()
                )
            except TimeoutException:
                if self.check_cloudflare(driver):
                    return data
                self.log("No results loaded.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            if not target_last_name:
                self.log("No last name in input; cannot match doctor.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            # Step 4: Iterate over results, scroll as needed, and open matching profile
            profile_opened = False
            last_count = -1

            for _ in range(10):  # up to 10 scroll iterations
                cards = driver.find_elements(By.CSS_SELECTOR, "li.basic")
                if not cards:
                    break

                if len(cards) == last_count:
                    # No new cards after scroll
                    break
                last_count = len(cards)

                for card in cards:
                    try:
                        name_el = card.find_element(By.CSS_SELECTOR, ".prov-name")
                        prov_name = name_el.text.strip()
                    except Exception:
                        continue

                    if not prov_name:
                        continue

                    prov_last = self.extract_last_name(prov_name)

                    if prov_last == target_last_name:
                        self.log(f"Matched last name '{target_last_name}' with result: {prov_name}")

                        # Prefer 'View Profile' button; fall back to name link
                        try:
                            view_profile = card.find_element(
                                By.CSS_SELECTOR,
                                ".readmore[role='button']"
                            )
                        except Exception:
                            try:
                                view_profile = card.find_element(By.CSS_SELECTOR, ".prov-name")
                            except Exception:
                                view_profile = None

                        if view_profile is None:
                            self.log("Could not find View Profile / name link; skipping this card.")
                            continue

                        self.safe_click(driver, view_profile)
                        time.sleep(2)
                        profile_opened = True
                        break  # out of cards loop

                if profile_opened:
                    break

                # Scroll down and try again
                driver.execute_script("window.scrollBy(0, 1200);")
                time.sleep(1.5)

            if not profile_opened:
                self.log("No result with matching last name found.")
                data["status"] = "DOCTOR NOT FOUND"
                return data

            # ----- Now on matched doctor's profile page -----

            # Step 5: Extract rating & reviews
            rating = "N/A"
            reviews = "0"
            try:
                rating = driver.find_element(By.CSS_SELECTOR, ".avg-ratings").text.strip()
            except:
                pass

            try:
                reviews = driver.find_element(By.CSS_SELECTOR, ".webmd-rate--number").text.strip()
            except:
                pass

            # Step 6: Extract Procedures
            try:
                btn_proc = driver.find_element(By.CSS_SELECTOR, "button.expand-button.procedure")
                self.safe_click(driver, btn_proc)
                time.sleep(1)
            except:
                pass
            procedures = [
                item.text.strip()
                for item in driver.find_elements(By.CSS_SELECTOR, ".remaining-items li span")
                if item.text.strip()
            ]

            # Step 7: Extract Conditions
            try:
                btn_cond = driver.find_element(By.CSS_SELECTOR, "button.expand-button.condition")
                self.safe_click(driver, btn_cond)
                time.sleep(1)
            except:
                pass
            conditions = [
                item.text.strip()
                for item in driver.find_elements(By.CSS_SELECTOR, ".remaining-items li span")
                if item.text.strip()
            ]

            data["details"] = {
                "rating": rating,
                "reviews": reviews,
                "procedures": procedures,
                "conditions": conditions
            }
            data["status"] = "Success"
            self.log(f"Success: {doctor_name}")

        except Exception as e:
            self.log(f"Process Error: {str(e)[:200]}")

        return data

    # ---------- Main run loop ----------

    def run_process(self, input_file, output_folder):
        self.log("Initializing Anti-Detect Browser...")
        
        options = uc.ChromeOptions()
        prefs = {"profile.managed_default_content_settings.images": 2}
        options.add_experimental_option("prefs", prefs)
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-gpu")
        options.add_argument(
            "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )

        if self.headless_var.get():
            options.add_argument("--headless=new")
            options.add_argument("--window-size=1920,1080")
        else:
            options.add_argument("--start-maximized")

        try:
            driver = uc.Chrome(options=options)
        except Exception as e:
            self.log(f"Driver Error: {e}")
            messagebox.showerror("Error", f"Could not start Chrome: {e}")
            self.is_running = False
            self.btn_start.config(state='normal', text="START PROCESSING", bg="#28a745")
            return

        all_results = []
        output_file_path = os.path.join(output_folder, "WEBMD_Results.json")

        try:
            with open(input_file, 'r') as f:
                lines = f.readlines()

            total = len(lines)
            self.log(f"Found {total} entries. Starting...")

            for i, line in enumerate(lines):
                if not line.strip():
                    continue
                parts = line.strip().split('\t')

                # Expect: ID, Name, City, State, Specialty
                if len(parts) >= 5:
                    doc_id, name, city, state, specialty = parts[0], parts[1], parts[2], parts[3], parts[4]
                    
                    self.log(f"[{i+1}/{total}] Processing: {name}")
                    res = self.scrape_doctor(driver, name, city, state, specialty)
                    res['id'] = doc_id
                    all_results.append(res)

                    with open(output_file_path, 'w', encoding='utf-8') as f:
                        json.dump(all_results, f, indent=4)
                    
                    time.sleep(random.uniform(4, 7)) 
                else:
                    self.log(f"Skipping line {i+1}: Bad format")

            self.log("--- JOB COMPLETE ---")
            messagebox.showinfo("Success", f"Done! Data saved to {output_file_path}")

        except Exception as e:
            self.log(f"Fatal Error: {e}")
            messagebox.showerror("Fatal Error", str(e))
        finally:
            try:
                driver.quit()
            except:
                pass
            self.is_running = False
            self.btn_start.config(state='normal', text="START PROCESSING", bg="#28a745")

if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    root = tk.Tk()
    app = WebMDDesktopApp(root)
    root.mainloop()

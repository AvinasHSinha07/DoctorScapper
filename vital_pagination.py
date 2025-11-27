# --- PYTHON 3.13 COMPATIBILITY PATCH ---
import sys
try:
    import setuptools
except ImportError:
    pass
# ---------------------------------------

import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, Checkbutton, BooleanVar
import threading
import json
import time
import random
import os
import re

# Keeping undetected_chromedriver because Vitals BLOCKS standard Selenium
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, ElementClickInterceptedException, StaleElementReferenceException

class VitalsDesktopApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Vitals.com Professional Scraper")
        self.root.geometry("850x750")

        # --- UI ELEMENTS (Matches Sharecare Style) ---
        header = tk.Label(root, text="Vitals.com Batch Scraper (Fixed + Pagination)", font=("Segoe UI", 16, "bold"))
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
        
        self.headless_var = BooleanVar(value=False)
        chk_headless = Checkbutton(options_frame, text="Headless Mode (Experimental on Vitals)", 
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

    # --- HELPER FUNCTIONS ---

    def safe_click(self, driver, element):
        """Forces a click using JS if standard click fails"""
        try:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
            time.sleep(0.3)
            element.click()
        except Exception:
            try:
                driver.execute_script("arguments[0].click();", element)
            except: pass

    def human_type(self, element, text):
        """Types slowly to avoid bot detection"""
        try:
            self.safe_click(element.parent, element)
            time.sleep(0.2)
            element.send_keys(Keys.CONTROL + "a")
            element.send_keys(Keys.DELETE)
            time.sleep(0.1)
            for char in text:
                element.send_keys(char)
                time.sleep(random.uniform(0.04, 0.12))
        except:
            element.send_keys(text)

    def clean_ui_obstacles(self, driver):
        """Detects and closes Popups, Cookies, and Overlays"""
        try:
            # 1. Accept Cookies (OneTrust / Onetrust)
            try:
                cookie_btn = driver.find_element(By.ID, "onetrust-accept-btn-handler")
                driver.execute_script("arguments[0].click();", cookie_btn)
                time.sleep(0.5)
            except: pass

            # 2. Close Newsletter/Survey Popups
            overlays = driver.find_elements(By.CSS_SELECTOR, "button[class*='close'], .modal-close, .webmd-modal__close, [aria-label='Close']")
            for overlay in overlays:
                if overlay.is_displayed():
                    driver.execute_script("arguments[0].click();", overlay)
                    time.sleep(0.5)
        except: pass

    def check_cloudflare(self, driver):
        """Checks for block and pauses"""
        if "blocked" in driver.title.lower() or "access denied" in driver.title.lower() or "challenge" in driver.current_url:
            print('\a')
            self.log("⚠️ CLOUDFLARE BLOCK DETECTED!")
            messagebox.showwarning("Blocked", "Cloudflare Block Detected.\n1. Go to Chrome.\n2. Solve CAPTCHA.\n3. Click OK here.")
            self.log("Resuming...")
            return True
        return False

    # --- CORE SCRAPING LOGIC ---

    def scrape_doctor(self, driver, doctor_name, city, state):
        data = {"doctor_name": doctor_name, "status": "Failed", "details": {}}
        target_last_name = doctor_name.split()[-1].lower() if doctor_name else ""

        try:
            # Step 1: Go to Vitals
            driver.get("https://www.vitals.com")
            time.sleep(2)
            self.clean_ui_obstacles(driver)
            self.check_cloudflare(driver)

            # Step 2: Search (FIXED LOGIC)
            try:
                search_selectors = [
                    "//input[contains(@placeholder, 'condition')]",
                    "//input[contains(@placeholder, 'Specialty')]",
                    "//input[contains(@class, 'webmd-input__inner')]",
                    "//form[@role='search']//input[@type='text']"
                ]
                
                name_input = None
                for xpath in search_selectors:
                    try:
                        name_input = WebDriverWait(driver, 2).until(EC.element_to_be_clickable((By.XPATH, xpath)))
                        if name_input: break
                    except: continue
                
                if not name_input:
                    self.log("Search input not found (Page load error?)")
                    return data

                self.human_type(name_input, doctor_name)
                time.sleep(0.5)

                try:
                    loc_input = driver.find_element(By.XPATH, "//input[@placeholder='Location' or contains(@class, 'location-input')]")
                    loc_input.send_keys(Keys.CONTROL + "a")
                    loc_input.send_keys(Keys.DELETE)
                    time.sleep(0.5)
                    self.human_type(loc_input, f"{city}, {state}")
                    time.sleep(1.5)
                    loc_input.send_keys(Keys.RETURN)
                except:
                    name_input.send_keys(Keys.RETURN)

                self.log(f"Searching: {doctor_name}")

                WebDriverWait(driver, 12).until(
                    lambda d: d.find_elements(By.CLASS_NAME, "provider-card") or 
                              "found nothing" in d.page_source.lower() or 
                              "0 results" in d.page_source.lower()
                )

            except TimeoutException:
                if self.check_cloudflare(driver): return data
                self.log("Search timed out - Vitals might be loading slowly.")
                return data

            # Step 3: Result Verification with PAGINATION
            if "found nothing" in driver.page_source.lower() or "0 results" in driver.page_source.lower():
                data["status"] = "DOCTOR NOT FOUND"
                return data

            profile_found = False
            page_count = 1
            max_pages = 5  # Scan up to 5 pages (approx 100 results) to find the doctor

            while page_count <= max_pages:
                try:
                    cards = driver.find_elements(By.CLASS_NAME, "provider-card")
                    self.log(f"Scanning Page {page_count} ({len(cards)} results)...")
                    
                    for card in cards:
                        try:
                            # Re-fetch text to avoid StaleElementReferenceException
                            if target_last_name in card.text.lower():
                                try:
                                    link = card.find_element(By.TAG_NAME, "a")
                                except:
                                    link = card.find_element(By.CSS_SELECTOR, ".cta-button")
                                
                                self.safe_click(driver, link)
                                profile_found = True
                                self.log("Match found! Opening profile...")
                                break
                        except StaleElementReferenceException:
                            continue # Element updated while we were looking, skip to next

                    if profile_found:
                        break # Exit the while loop

                    # If not found, try NEXT PAGE
                    if page_count < max_pages:
                        try:
                            # Vitals Pagination Selectors
                            next_btn = driver.find_element(By.CSS_SELECTOR, "a[aria-label='Next'], li.pagination-next a, a.next-page")
                            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", next_btn)
                            time.sleep(1)
                            next_btn.click()
                            self.log("Going to next page...")
                            time.sleep(3) # Wait for new results
                            page_count += 1
                        except NoSuchElementException:
                            self.log("No more pages available.")
                            break
                    else:
                        break # Max pages reached

                except Exception as e:
                    self.log(f"Pagination error: {str(e)[:50]}")
                    break
            
            if not profile_found:
                data["status"] = "DOCTOR NOT FOUND (Name mismatch after scanning pages)"
                return data

            # Step 4: Extraction
            try:
                WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.CLASS_NAME, "quickfacts-card")))
                self.clean_ui_obstacles(driver)

                # Init Vars
                rating, reviews, years_exp, specialties = "N/A", "0", "N/A", []

                # A. Rating & Reviews
                try:
                    rating = driver.find_element(By.CSS_SELECTOR, ".quickfacts-card .rating-value").text.strip()
                except: pass
                
                try:
                    rev_text = driver.find_element(By.CSS_SELECTOR, ".quickfacts-card .rating-links").text.strip()
                    reviews = re.findall(r'\d+', rev_text)[0] if re.findall(r'\d+', rev_text) else "0"
                except: pass

                # B. Experience
                try:
                    icon = driver.find_element(By.CSS_SELECTOR, ".icons-calendar-o")
                    exp_text = icon.find_element(By.XPATH, "./..").text
                    years_exp = "".join(filter(str.isdigit, exp_text))
                except: pass

                # C. Specialties
                try:
                    driver.execute_script("window.scrollBy(0, 500);")
                    try:
                        spec_list = driver.find_element(By.ID, "specialty-expertise").find_elements(By.TAG_NAME, "li")
                    except:
                        spec_list = driver.find_element(By.CLASS_NAME, "specialty-expertise").find_elements(By.TAG_NAME, "li")
                    specialties = [li.text.strip() for li in spec_list if li.text.strip()]
                except: pass

                data["details"] = {
                    "rating": rating,
                    "reviews": reviews,
                    "years_experience": years_exp,
                    "areas_of_expertise": specialties
                }
                data["status"] = "Success"
                self.log(f"Success: {doctor_name}")

            except Exception:
                self.log("Failed to extract specific details (Page layout mismatch).")

        except Exception as e:
            self.log(f"Process Error: {str(e)[:50]}")

        return data

    def run_process(self, input_file, output_folder):
        self.log("Initializing Anti-Detect Browser...")
        
        # --- BROWSER SETUP ---
        options = uc.ChromeOptions()
        prefs = {"profile.managed_default_content_settings.images": 2}
        options.add_experimental_option("prefs", prefs)
        
        if self.headless_var.get():
            options.add_argument("--headless=new")
        else:
            options.add_argument("--start-maximized")

        try:
            driver = uc.Chrome(options=options)
        except Exception as e:
            self.log(f"Driver Error: {e}")
            messagebox.showerror("Error", f"Could not start Chrome: {e}")
            self.is_running = False
            self.btn_start.config(state='normal', text="START PROCESSING")
            return

        all_results = []
        output_file_path = os.path.join(output_folder, "VITALS_Results.json")

        try:
            with open(input_file, 'r') as f:
                lines = f.readlines()

            total = len(lines)
            self.log(f"Found {total} entries. Starting...")

            for i, line in enumerate(lines):
                if not line.strip(): continue
                parts = line.strip().split('\t')

                if len(parts) >= 4:
                    doc_id, name, city, state = parts[0], parts[1], parts[2], parts[3]
                    
                    self.log(f"[{i+1}/{total}] Processing: {name}")
                    res = self.scrape_doctor(driver, name, city, state)
                    res['id'] = doc_id
                    all_results.append(res)

                    with open(output_file_path, 'w', encoding='utf-8') as f:
                        json.dump(all_results, f, indent=4)
                    
                    time.sleep(random.uniform(4, 7)) # Increased sleep for Vitals safety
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
            except: pass
            self.is_running = False
            self.btn_start.config(state='normal', text="START PROCESSING", bg="#28a745")

if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()
    root = tk.Tk()
    app = VitalsDesktopApp(root)
    root.mainloop()
import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox
import threading
import json
import time
import random
import os
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
import undetected_chromedriver as uc


class VitalsDesktopApp:

    def __init__(self, root):
        self.root = root
        self.root.title("Vitals.com Anti-Detect Scraper")
        self.root.geometry("900x700")

        # --- UI HEADER ---
        tk.Label(root, text="Vitals.com Scraper (Cloudflare Bypass)", font=("Segoe UI", 16, "bold")).pack(pady=15)

        # --- INPUTS ---
        frame_in = tk.Frame(root)
        frame_in.pack(pady=5, padx=20, fill='x')
        tk.Label(frame_in, text="Input File (.txt):", width=15, anchor='w').pack(side=tk.LEFT)
        self.entry_input = tk.Entry(frame_in)
        self.entry_input.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(frame_in, text="Browse", command=self.select_input).pack(side=tk.LEFT)

        frame_out = tk.Frame(root)
        frame_out.pack(pady=5, padx=20, fill='x')
        tk.Label(frame_out, text="Output Folder:", width=15, anchor='w').pack(side=tk.LEFT)
        self.entry_output = tk.Entry(frame_out)
        self.entry_output.pack(side=tk.LEFT, fill='x', expand=True, padx=5)
        tk.Button(frame_out, text="Browse", command=self.select_output).pack(side=tk.LEFT)

        # --- CONTROLS ---
        self.btn_start = tk.Button(root, text="START SCRAPER", bg="#d9534f", fg="white", font=("Segoe UI", 11, "bold"), command=self.start_thread)
        self.btn_start.pack(pady=20)

        self.log_area = scrolledtext.ScrolledText(root, width=100, height=20, state='disabled', font=("Consolas", 9))
        self.log_area.pack(pady=10, padx=20)

        self.is_running = False

    def log(self, msg):
        self.log_area.config(state='normal')
        self.log_area.insert(tk.END, f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        self.log_area.see(tk.END)
        self.log_area.config(state='disabled')
        self.root.update_idletasks()

    def select_input(self):
        f = filedialog.askopenfilename(filetypes=[("Text Files", "*.txt")])
        if f: self.entry_input.delete(0, tk.END); self.entry_input.insert(0, f)

    def select_output(self):
        f = filedialog.askdirectory()
        if f: self.entry_output.delete(0, tk.END); self.entry_output.insert(0, f)

    def start_thread(self):
        if not self.is_running:
            if not self.entry_input.get() or not self.entry_output.get():
                messagebox.showerror("Error", "Please select input file and output folder")
                return
            self.is_running = True
            self.btn_start.config(state='disabled', text="Running...", bg="#6c757d")
            threading.Thread(target=self.run_process, args=(self.entry_input.get(), self.entry_output.get()), daemon=True).start()

    # --- HUMAN BEHAVIOR SIMULATION ---
    def human_type(self, element, text):
        """Types slowly like a real person to avoid bot detection"""
        element.click()
        time.sleep(random.uniform(0.2, 0.5))
        element.send_keys(Keys.CONTROL + "a")
        element.send_keys(Keys.DELETE)
        time.sleep(0.3)
        for char in text:
            element.send_keys(char)
            time.sleep(random.uniform(0.05, 0.15))  # Random typing speed

    def check_cloudflare(self, driver):
        """Checks if we are blocked and pauses the script for the user to fix it"""
        if "blocked" in driver.title.lower() or "access denied" in driver.title.lower():
            self.log("⚠️ CLOUDFLARE BLOCK DETECTED!")
            messagebox.showwarning("Blocked", "Cloudflare has blocked the script.\n\n1. Go to the Chrome window.\n2. Solve the CAPTCHA manually.\n3. Wait for the Vitals homepage.\n4. Click OK here to resume.")
            self.log("Resuming...")
            return True
        return False

    # --- SCRAPING LOGIC ---
    def scrape_doctor(self, driver, doctor_name, city, state):
        data = {"doctor_name": doctor_name, "status": "Failed", "details": {}}
        target_last_name = doctor_name.split()[-1].lower() if doctor_name else ""

        try:
            # 1. Go to Homepage
            driver.get("https://www.vitals.com")
            time.sleep(2)
            self.check_cloudflare(driver)

            # 2. Search
            try:
                name_input = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable((By.XPATH, "//input[contains(@placeholder, 'condition') or contains(@placeholder, 'Specialty')]"))
                )
                self.human_type(name_input, doctor_name)
                time.sleep(0.5)

                loc_input = driver.find_element(By.XPATH, "//input[@placeholder='Location']")
                self.human_type(loc_input, f"{city}, {state}")
                time.sleep(1.5)  # Wait for location dropdown
                loc_input.send_keys(Keys.RETURN)
                self.log(f"Searching for: {doctor_name}")

                WebDriverWait(driver, 10).until(
                    lambda d: d.find_elements(By.CLASS_NAME, "provider-card") or "found nothing" in d.page_source.lower()
                )
            except TimeoutException:
                if self.check_cloudflare(driver):
                    return data  # Retry manually next time
                self.log("Search timed out.")
                return data

            # 3. Select Profile
            if "found nothing" in driver.page_source.lower():
                data["status"] = "DOCTOR NOT FOUND"
                return data

            profile_found = False
            try:
                cards = driver.find_elements(By.CLASS_NAME, "provider-card")
                for card in cards:
                    # Check if Last Name is in the card title
                    if target_last_name in card.text.lower():
                        link = card.find_element(By.TAG_NAME, "a")
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", link)
                        time.sleep(0.5)
                        link.click()
                        profile_found = True
                        self.log("Profile matched. Opening...")
                        break

                if not profile_found:
                    data["status"] = "DOCTOR NOT FOUND (Name mismatch)"
                    return data
            except Exception as e:
                self.log(f"Selection error: {e}")
                return data

            # 4. Extract Data
            try:
                WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.CLASS_NAME, "quickfacts-card")))

                # Init variables
                rating, experience, specialties = "0", "0", []

                # Extract Rating
                try:
                    rating = driver.find_element(By.XPATH, "//div[@class='card-rating']//span[@class='rating-number']").text.strip()
                except:
                    pass

                # Extract Experience
                try:
                    exp_txt = driver.find_element(By.XPATH, "//i[contains(@class, 'icons-calendar-o')]/parent::li").text
                    experience = "".join(filter(str.isdigit, exp_txt)) or "0"
                except:
                    pass

                # Extract Specialties
                try:
                    expertise = driver.find_elements(By.XPATH, "//div[@id='specialty-expertise']//ul//li")
                    specialties = [item.text.strip() for item in expertise]
                except:
                    pass

                data["details"] = {
                    "rating": rating,
                    "experience": experience,
                    "specialties": specialties
                }
                data["status"] = "Success"
                self.log(f"Success: {doctor_name}")

            except Exception:
                self.log("Failed to extract profile details.")

        except Exception as e:
            self.log(f"Error: {e}")

        return data

    def run_process(self, input_file, output_folder):
        self.log("Starting Anti-Detect Browser...")
        self.log("Please wait for Chrome to download/update...")
        
        # --- ANTI-DETECT SETUP ---
        options = uc.ChromeOptions()
        options.add_argument("--start-maximized")

        try:
            driver = uc.Chrome(options=options)
        except Exception as e:
            self.log(f"Driver Error: {e}")
            messagebox.showerror("Driver Error", "Could not start Chrome.\nClose all Chrome windows and try again.")
            self.is_running = False
            self.btn_start.config(state='normal', text="START SCRAPER")
            return

        output_file = os.path.join(output_folder, "VITALS_Results.json")
        all_data = []

        try:
            with open(input_file, 'r') as f:
                lines = f.readlines()

            total = len(lines)

            for i, line in enumerate(lines):
                if not line.strip(): continue
                parts = line.strip().split('\t')

                if len(parts) >= 4:
                    doc_id, name, city, state = parts[0], parts[1], parts[2], parts[3]
                    self.log(f"Processing [{i+1}/{total}]: {name}")
                    res = self.scrape_doctor(driver, name, city, state)
                    res['id'] = doc_id
                    all_data.append(res)

                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(all_data, f, indent=4)

                    # Random sleep is crucial for Vitals
                    time.sleep(random.uniform(3, 6))

            messagebox.showinfo("Success", "Scraping Completed!")

        except Exception as e:
            self.log(f"Fatal Error: {e}")

        finally:
            driver.quit()
            self.is_running = False
            self.btn_start.config(state='normal', text="START SCRAPER", bg="#d9534f")


if __name__ == "__main__":
    from multiprocessing import freeze_support
    freeze_support()

    root = tk.Tk()
    app = VitalsDesktopApp(root)
    root.mainloop()

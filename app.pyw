import sys
import json
import os
import winsound
from datetime import datetime
from pathlib import Path
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QLineEdit, QPushButton, QLabel, QListWidget, QListWidgetItem,
                             QTextEdit, QDialog, QColorDialog, QScrollArea, QMenu, QMessageBox, QFileDialog)
from PyQt6.QtCore import Qt, QPoint, QSize, QTimer, QPropertyAnimation, QEasingCurve, QRect, QPointF
from PyQt6.QtGui import QFont, QColor, QPainter, QBrush, QPen, QLinearGradient, QPolygonF, QFontMetrics, QPixmap, QIcon
from PyQt6.QtCore import pyqtSignal

class StickyNote:
    def __init__(self, note_id, title="", content="", color="#FFE5B4", x=100, y=100, minimized=False, attached=True):
        self.id = note_id
        self.title = title
        self.pages = [content]  # List of pages instead of single content
        self.color = color
        self.x = x
        self.y = y
        self.minimized = minimized
        self.attached = attached
        self.created = datetime.now().isoformat()
        self.starred = False
        self.locked = False
        self.alarm_time = None
        self.always_on_top = False
        self.current_page = 0  # Track current page
        self.attachments = []  # List of attachment file paths
        self.font_family = "Segoe UI"  # Default font
        self.font_size = 12  # Default font size
    
    @property
    def content(self):
        """Get content from current page for backward compatibility"""
        return self.pages[self.current_page] if self.pages else ""
    
    @content.setter
    def content(self, value):
        """Set content for current page"""
        if not self.pages:
            self.pages = [value]
        else:
            self.pages[self.current_page] = value
    
    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'pages': self.pages,
            'color': self.color,
            'x': self.x,
            'y': self.y,
            'minimized': self.minimized,
            'attached': self.attached,
            'created': self.created,
            'starred': self.starred,
            'locked': self.locked,
            'alarm_time': self.alarm_time,
            'always_on_top': self.always_on_top,
            'current_page': self.current_page,
            'attachments': self.attachments,
            'font_family': self.font_family,
            'font_size': self.font_size
        }
    
    @staticmethod
    def from_dict(data):
        note = StickyNote(
            data['id'], data['title'], data.get('content', ''),
            data.get('color', '#FFE5B4'),
            data.get('x', 100), data.get('y', 100),
            data.get('minimized', False), data.get('attached', True)
        )
        # Handle migration from old format (single content) to new format (pages)
        if 'pages' in data:
            note.pages = data['pages']
        else:
            note.pages = [data.get('content', '')]
        
        # Load attachments and metadata
        note.attachments = data.get('attachments', [])
        note.current_page = data.get('current_page', 0)
        note.starred = data.get('starred', False)
        note.locked = data.get('locked', False)
        note.alarm_time = data.get('alarm_time')
        note.always_on_top = data.get('always_on_top', False)
        note.font_family = data.get('font_family', 'Segoe UI')
        note.font_size = data.get('font_size', 12)
        return note


class DesktopNote(QWidget):
    close_signal = pyqtSignal(str)
    edit_signal = pyqtSignal(str)
    attached_signal = pyqtSignal(str)
    minimize_signal = pyqtSignal(str, bool)
    position_changed = pyqtSignal()
    
    def __init__(self, note, main_window, parent=None):
        super().__init__(parent)
        self.note = note
        self.main_window = main_window
        self.dragging = False
        self.drag_start = None
        self.resizing = False
        self.resize_edge = None
        self.resize_start_pos = None
        self.resize_start_rect = None
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent;")
        
        if note.minimized:
            self.setGeometry(note.x, note.y, 64, 64)
        else:
            self.setGeometry(note.x, note.y, 300, 350)
        
        self.rotation_angle = 0
        self.rotation_timer = QTimer()
        self.rotation_timer.timeout.connect(self.rotate_pin)
        self.rotation_timer.start(50)
        
        # Enable drag and drop
        self.setAcceptDrops(True)
        
        # Hover preview for attachments
        self.hovering_attachment = None
        self.preview_window = None
        self.setMouseTracking(True)
        
        # Scroll offset for content
        self.scroll_offset = 0
        self.scroll_delta = 0
        self.scrollbar_dragging = False
        self.max_scroll = 0
        self.scrollbar_height = 0
        self.scrollbar_rect = QRect()
        
        # Direct editing mode
        self.editing_mode = False
        self.editing_text = ""
        self.cursor_position = 0
        self.text_edit_start_x = 20
        self.text_edit_start_y = 85
        self.text_edit_width = 0
        self.text_edit_height = 0
    def is_on_menu_dots(self, pos):
        """Check if position is on the 3-dots menu button"""
        if self.note.minimized:
            return False
        x, y = pos.x(), pos.y()
        return x > self.width() - 25 and y < 28
    
    def is_on_pin(self, pos):
        """Check if position is on the pin"""
        if self.note.minimized:
            return False
        x, y = pos.x(), pos.y()
        pin_x = self.width() // 2 - 16
        pin_y = 25
        return pin_x <= x <= pin_x + 32 and pin_y <= y <= pin_y + 32
    
    def get_edge_at_position(self, pos):
        """Detect which edge the cursor is near for resizing"""
        x, y = pos.x(), pos.y()
        w, h = self.width(), self.height()
        edge_size = 10
        
        if not self.note.minimized and y > 40:  # Below title area
            if x < edge_size and y < h - edge_size:
                return 'left'
            elif x > w - edge_size and y < h - edge_size:
                return 'right'
            elif y > h - edge_size:
                if x < edge_size:
                    return 'bottom-left'
                elif x > w - edge_size:
                    return 'bottom-right'
                else:
                    return 'bottom'
        return None
    
    def rotate_pin(self):
        self.rotation_angle = (self.rotation_angle + 3) % 360
        self.update()
    
    def is_on_prev_button(self, pos):
        """Check if position is on previous page button"""
        if self.note.minimized or len(self.note.pages) <= 1:
            return False
        x, y = pos.x(), pos.y()
        button_x = 20
        button_y = self.height() - 35
        return button_x <= x <= button_x + 20 and button_y <= y <= button_y + 25
    
    def is_on_next_button(self, pos):
        """Check if position is on next page button"""
        if self.note.minimized or len(self.note.pages) <= 1:
            return False
        x, y = pos.x(), pos.y()
        button_x = self.width() - 40
        button_y = self.height() - 35
        return button_x <= x <= button_x + 20 and button_y <= y <= button_y + 25
    
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        if self.note.minimized:
            pin_color = QColor('#FF5555')
            painter.setBrush(QBrush(pin_color))
            painter.setPen(QPen(QColor(255, 100, 100), 2))
            painter.drawEllipse(16, 16, 32, 32)
            painter.setBrush(QBrush(QColor(255, 150, 150, 100)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(21, 21, 10, 10)
        else:
            # Draw book-like background with page animation
            gradient = QLinearGradient(0, 0, self.width(), self.height())
            color = QColor(self.note.color)
            gradient.setColorAt(0, color.lighter(110))
            gradient.setColorAt(1, color.darker(110))
            
            painter.setBrush(QBrush(gradient))
            painter.setPen(QPen(QColor(0, 0, 0, 20), 1))
            painter.drawRect(10, 35, self.width() - 20, self.height() - 45)
            
            # Draw shadow
            painter.setPen(QPen(QColor(0, 0, 0, 40), 2))
            painter.drawEllipse(15, self.height() - 20, self.width() - 30, 25)
            
            pin_x, pin_y = self.width() // 2 - 16, 25
            pin_color = QColor('#FF5555')
            painter.setBrush(QBrush(pin_color))
            painter.setPen(QPen(QColor(255, 100, 100), 2))
            painter.drawEllipse(pin_x, pin_y, 32, 32)
            
            painter.setBrush(QBrush(QColor(255, 150, 150, 100)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(pin_x + 5, pin_y + 5, 10, 10)
            
            painter.setPen(QPen(QColor(0, 0, 0, 200)))
            title_font = QFont('Segoe Print', 12, QFont.Weight.Bold)
            painter.setFont(title_font)
            
            # Build title with star if starred
            display_title = ("★ " if self.note.starred else "") + (self.note.title or "Untitled")
            painter.drawText(20, 50, self.width() - 40, 30, Qt.TextFlag.TextWordWrap, display_title)
            
            # Set up clipping region for scrollable content
            content_clip_rect = QRect(20, 85, self.width() - 30, self.height() - 115)
            painter.setClipRect(content_clip_rect)
            
            # Draw scrollable content with clipping
            content_font = QFont(self.note.font_family, self.note.font_size)
            painter.setFont(content_font)
            content_rect = QRect(20, 85 - self.scroll_offset, self.width() - 30, self.height() - 115)
            
            if self.editing_mode:
                # Draw text being edited
                painter.drawText(content_rect, Qt.TextFlag.TextWordWrap, self.editing_text)
                
                # Draw cursor
                painter.setPen(QPen(QColor(0, 0, 0, 200), 2))
                
                # Calculate cursor position (simplified - shows vertical line)
                lines = self.editing_text[:self.cursor_position].split('\n')
                line_num = len(lines) - 1
                text_in_line = lines[-1]
                
                fm = painter.fontMetrics()
                line_height = fm.lineSpacing()
                cursor_x = content_rect.x() + fm.horizontalAdvance(text_in_line)
                cursor_y = content_rect.y() + (line_num * line_height)
                
                # Draw blinking cursor line
                painter.drawLine(cursor_x, cursor_y, cursor_x, cursor_y + line_height)
                
                # Draw editing hint
                painter.setClipRect(QRect())  # Remove clip to draw hint
                painter.setPen(QPen(QColor(100, 150, 255, 100)))
                painter.setFont(QFont('Segoe Print', 8))
                painter.drawText(self.width() - 90, 50, 80, 20, Qt.AlignmentFlag.AlignRight, "(Press ESC to save)")
            else:
                # Normal display mode
                painter.drawText(content_rect, Qt.TextFlag.TextWordWrap, self.note.content)
            
            # Remove clipping for UI elements
            painter.setClipRect(QRect())
            
            # Calculate scroll bounds for wheel scrolling (no visual scrollbar)
            content_height = painter.fontMetrics().height() * (len(self.note.content) // 40 + 1)
            viewport_height = self.height() - 115
            self.max_scroll = max(0, content_height - viewport_height)
            
            # Calculate scrollbar rect for interaction (even though invisible)
            if self.max_scroll > 0:
                scrollbar_width = 6
                scrollbar_x = self.width() - 10
                scrollbar_track_height = viewport_height - 20
                scrollbar_height = max(20, int((viewport_height / content_height) * scrollbar_track_height))
                handle_y = 85 + int((self.scroll_offset / self.max_scroll) * (scrollbar_track_height - scrollbar_height))
                self.scrollbar_rect = QRect(scrollbar_x, handle_y, scrollbar_width, scrollbar_height)
            else:
                self.scrollbar_rect = QRect()
            
            # Draw 3-dots menu button in upper right (inside the note)
            painter.setPen(QPen(QColor(0, 0, 0, 150), 1.5))
            dot_x = self.width() - 15
            dot_y = 12
            dot_radius = 1.2
            painter.drawEllipse(QPointF(dot_x, dot_y), dot_radius, dot_radius)
            painter.drawEllipse(QPointF(dot_x, dot_y + 6), dot_radius, dot_radius)
            painter.drawEllipse(QPointF(dot_x, dot_y + 12), dot_radius, dot_radius)
            
            # Draw attachment indicator if files are attached
            if self.note.attachments:
                # Draw attachment thumbnails at the bottom of the note
                thumbnail_size = 40
                thumbnail_spacing = 5
                start_x = 20
                y_position = self.height() - 60
                
                for idx, attachment in enumerate(self.note.attachments[:5]):  # Show up to 5 thumbnails
                    x_position = start_x + (idx * (thumbnail_size + thumbnail_spacing))
                    
                    # Check if it's an image
                    if attachment.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.bmp')):
                        try:
                            # Draw thumbnail
                            pixmap = QPixmap(attachment)
                            if not pixmap.isNull():
                                scaled = pixmap.scaledToHeight(thumbnail_size, Qt.TransformationMode.SmoothTransformation)
                                painter.drawPixmap(x_position, y_position, scaled)
                            else:
                                # Fallback: draw icon
                                painter.setPen(QPen(QColor(100, 100, 100)))
                                painter.drawRect(x_position, y_position, thumbnail_size, thumbnail_size)
                                painter.drawText(x_position, y_position + 15, thumbnail_size, 20, Qt.AlignmentFlag.AlignCenter, "🖼️")
                        except:
                            # Error loading image: draw placeholder
                            painter.setPen(QPen(QColor(100, 100, 100)))
                            painter.drawRect(x_position, y_position, thumbnail_size, thumbnail_size)
                    else:
                        # Non-image file: draw file type icon
                        painter.setPen(QPen(QColor(100, 100, 100)))
                        painter.setBrush(QBrush(QColor(200, 200, 200, 100)))
                        painter.drawRect(x_position, y_position, thumbnail_size, thumbnail_size)
                        
                        # Draw file type icon
                        if attachment.lower().endswith('.pdf'):
                            painter.drawText(x_position, y_position + 15, thumbnail_size, 20, Qt.AlignmentFlag.AlignCenter, "📄")
                        else:
                            painter.drawText(x_position, y_position + 15, thumbnail_size, 20, Qt.AlignmentFlag.AlignCenter, "📎")
                
                # Draw count if more than 5
                if len(self.note.attachments) > 5:
                    painter.setPen(QPen(QColor(0, 0, 0, 200)))
                    painter.setFont(QFont('Segoe Print', 8, QFont.Weight.Bold))
                    painter.drawText(start_x, self.height() - 15, f"+{len(self.note.attachments) - 5} more")
            
            # Draw resize indicators (small squares on edges)
            painter.setPen(QPen(QColor(0, 0, 0, 50), 1))
            painter.setBrush(QBrush(QColor(0, 0, 0, 20)))
            # Bottom-right corner
            painter.drawRect(self.width() - 12, self.height() - 50, 10, 10)
            # Bottom-left corner
            painter.drawRect(2, self.height() - 50, 10, 10)
    
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            # Check if clicked on scrollbar
            if self.scrollbar_rect.contains(event.position().toPoint()):
                self.scrollbar_dragging = True
                return
            
            # Check if clicked on menu dots
            if self.is_on_menu_dots(event.position().toPoint()):
                self.contextMenuEvent(event)
                return
            
            # Check if clicked on pin
            if self.is_on_pin(event.position().toPoint()):
                self.play_minimize_sound()
                self.note.minimized = True
                self.setGeometry(self.note.x, self.note.y, 64, 64)
                self.minimize_signal.emit(self.note.id, True)
                return
            
            edge = self.get_edge_at_position(event.position().toPoint())
            if edge:
                self.resizing = True
                self.resize_edge = edge
                self.resize_start_pos = event.globalPosition().toPoint()
                self.resize_start_rect = self.geometry()
                if edge.endswith('right'):
                    self.setCursor(Qt.CursorShape.SizeHorCursor)
                elif edge.endswith('left'):
                    self.setCursor(Qt.CursorShape.SizeHorCursor)
                elif edge.endswith('bottom'):
                    self.setCursor(Qt.CursorShape.SizeVerCursor)
            else:
                # Check if clicking in content area - enable editing mode
                x, y = event.position().x(), event.position().y()
                content_x = self.text_edit_start_x
                content_y = self.text_edit_start_y
                content_width = self.width() - 50
                content_height = self.height() - 115
                
                if (content_x <= x <= content_x + content_width and 
                    content_y <= y <= content_y + content_height and
                    not self.note.minimized and not self.editing_mode):
                    # Enable editing mode on single click in content area
                    self.editing_mode = True
                    self.editing_text = self.note.content
                    self.cursor_position = len(self.editing_text)
                    self.setCursor(Qt.CursorShape.IBeamCursor)
                    self.update()
                    self.setFocus()
                else:
                    # Normal drag behavior
                    self.dragging = True
                    self.drag_start = event.globalPosition().toPoint() - self.pos()
                    self.setCursor(Qt.CursorShape.ClosedHandCursor)
    
    def mouseDoubleClickEvent(self, event):
        """Enable direct editing mode on double-click in content area"""
        if event.button() == Qt.MouseButton.LeftButton:
            # Check if double-click is in the content area (not on buttons or menu)
            x, y = event.position().x(), event.position().y()
            
            # Content area bounds
            content_x = self.text_edit_start_x
            content_y = self.text_edit_start_y
            content_width = self.width() - 50
            content_height = self.height() - 115
            
            # Check if click is in content area
            if (content_x <= x <= content_x + content_width and 
                content_y <= y <= content_y + content_height and
                not self.note.minimized):
                # Enter editing mode
                self.editing_mode = True
                self.editing_text = self.note.content
                self.cursor_position = len(self.editing_text)
                self.setCursor(Qt.CursorShape.IBeamCursor)
                self.update()
    
    def keyPressEvent(self, event):
        """Handle keyboard input in editing mode"""
        if not self.editing_mode:
            return
        
        key = event.key()
        text = event.text()
        
        if key == Qt.Key.Key_Escape:
            # Exit editing mode
            self.editing_mode = False
            self.note.content = self.editing_text
            self.main_window.save_notes()
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
        elif key == Qt.Key.Key_Return or key == Qt.Key.Key_Enter:
            # Add new line
            self.editing_text = (self.editing_text[:self.cursor_position] + 
                                '\n' + 
                                self.editing_text[self.cursor_position:])
            self.cursor_position += 1
            self.update()
        elif key == Qt.Key.Key_Backspace:
            # Delete character before cursor
            if self.cursor_position > 0:
                self.editing_text = (self.editing_text[:self.cursor_position - 1] + 
                                    self.editing_text[self.cursor_position:])
                self.cursor_position -= 1
                self.update()
        elif key == Qt.Key.Key_Delete:
            # Delete character at cursor
            if self.cursor_position < len(self.editing_text):
                self.editing_text = (self.editing_text[:self.cursor_position] + 
                                    self.editing_text[self.cursor_position + 1:])
                self.update()
        elif key == Qt.Key.Key_Left:
            # Move cursor left
            if self.cursor_position > 0:
                self.cursor_position -= 1
                self.update()
        elif key == Qt.Key.Key_Right:
            # Move cursor right
            if self.cursor_position < len(self.editing_text):
                self.cursor_position += 1
                self.update()
        elif key == Qt.Key.Key_Home:
            # Move to start of line
            self.cursor_position = self.editing_text.rfind('\n', 0, self.cursor_position) + 1
            self.update()
        elif key == Qt.Key.Key_End:
            # Move to end of line
            next_newline = self.editing_text.find('\n', self.cursor_position)
            if next_newline == -1:
                self.cursor_position = len(self.editing_text)
            else:
                self.cursor_position = next_newline
            self.update()
        elif text and text.isprintable():
            # Add character at cursor
            self.editing_text = (self.editing_text[:self.cursor_position] + 
                                text + 
                                self.editing_text[self.cursor_position:])
            self.cursor_position += 1
            self.update()
    
    def show_attachment_preview(self, file_path, global_pos):
        """Show a preview window for the attachment on hover"""
        if not file_path.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.bmp')):
            return  # Only show preview for images
        
        # Create preview window if not exists
        if self.preview_window is None:
            self.preview_window = QWidget(self.main_window)
            self.preview_window.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
            self.preview_window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.preview_window.setStyleSheet("background: transparent;")
        
        # Load and display image
        pixmap = QPixmap(file_path)
        if not pixmap.isNull():
            # Scale to preview size (max 300x300)
            preview_size = min(300, max(100, pixmap.width(), pixmap.height()))
            scaled_pixmap = pixmap.scaledToHeight(preview_size, Qt.TransformationMode.SmoothTransformation)
            
            # Create label to show image
            self.preview_window.setFixedSize(scaled_pixmap.width() + 10, scaled_pixmap.height() + 10)
            
            # Paint the preview
            def paint_preview(event):
                p = QPainter(self.preview_window)
                p.fillRect(self.preview_window.rect(), QColor(255, 255, 255, 240))
                p.drawPixmap(5, 5, scaled_pixmap)
            
            self.preview_window.paintEvent = paint_preview
            
            # Position window near cursor
            self.preview_window.move(global_pos.x() + 10, global_pos.y() + 10)
            self.preview_window.show()
    
    def mouseMoveEvent(self, event):
        # Check attachment hover for preview
        if self.note.attachments and not self.note.minimized:
            thumbnail_size = 40
            thumbnail_spacing = 5
            start_x = 20
            y_position = self.height() - 60
            
            hovered = False
            for idx, attachment in enumerate(self.note.attachments[:5]):
                x_position = start_x + (idx * (thumbnail_size + thumbnail_spacing))
                rect = QRect(x_position, y_position, thumbnail_size, thumbnail_size)
                if rect.contains(event.position().toPoint()):
                    hovered = True
                    self.hovering_attachment = attachment
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                    self.show_attachment_preview(attachment, event.globalPosition().toPoint())
                    break
            
            if not hovered:
                self.hovering_attachment = None
                if self.preview_window:
                    self.preview_window.hide()
        
        if self.scrollbar_dragging:
            # Handle scrollbar dragging
            scrollbar_y = event.position().y()
            viewport_height = self.height() - 105
            scrollbar_track_height = viewport_height - self.scrollbar_height
            scroll_ratio = max(0, min(1, (scrollbar_y - 85) / scrollbar_track_height)) if scrollbar_track_height > 0 else 0
            self.scroll_offset = int(scroll_ratio * self.max_scroll)
            self.update()
            return
        
        if not self.resizing:
            edge = self.get_edge_at_position(event.position().toPoint())
            if edge:
                if edge.endswith('right') or edge.endswith('left'):
                    self.setCursor(Qt.CursorShape.SizeHorCursor)
                elif edge.endswith('bottom'):
                    self.setCursor(Qt.CursorShape.SizeVerCursor)
            elif self.dragging:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
        
        if self.resizing:
            delta = event.globalPosition().toPoint() - self.resize_start_pos
            new_rect = QRect(self.resize_start_rect)
            
            if 'right' in self.resize_edge:
                new_rect.setWidth(max(150, self.resize_start_rect.width() + delta.x()))
            if 'left' in self.resize_edge:
                new_rect.setX(self.resize_start_rect.x() + delta.x())
                new_rect.setWidth(max(150, self.resize_start_rect.width() - delta.x()))
            if 'bottom' in self.resize_edge:
                new_rect.setHeight(max(150, self.resize_start_rect.height() + delta.y()))
            
            self.setGeometry(new_rect)
            self.update()
        
        elif self.dragging:
            new_pos = event.globalPosition().toPoint() - self.drag_start
            self.move(new_pos)
            self.note.x = self.x()
            self.note.y = self.y()
            self.position_changed.emit()
            
            # Check if dragging over panel
            panel_rect = self.main_window.panel_widget.geometry()
            global_panel_rect = self.main_window.mapToGlobal(panel_rect.topLeft())
            panel_rect.moveTo(global_panel_rect)
            
            if panel_rect.contains(event.globalPosition().toPoint()):
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
    
    def wheelEvent(self, event):
        """Handle mouse wheel scrolling"""
        if not self.note.minimized:
            # Scroll up/down by changing scroll offset
            delta = event.angleDelta().y()
            self.scroll_offset = max(0, self.scroll_offset - delta // 12)
            
            # Limit scrolling to content bounds
            fm = QFontMetrics(QFont('Segoe Print', 10))
            max_scroll = max(0, fm.height() * (len(self.note.content) // 30) - (self.height() - 105))
            self.scroll_offset = min(self.scroll_offset, max_scroll)
            
            self.update()
    
    def mouseReleaseEvent(self, event):
        self.scrollbar_dragging = False
        self.resizing = False
        self.dragging = False
        self.resize_edge = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        
        # Check if dropped on panel (only if main window is visible)
        if self.main_window.isVisible():
            panel_rect = self.main_window.panel_widget.geometry()
            global_panel_rect = self.main_window.mapToGlobal(panel_rect.topLeft())
            panel_rect.moveTo(global_panel_rect)
            
            if panel_rect.contains(event.globalPosition().toPoint()):
                self.play_attach_sound()
                self.attached_signal.emit(self.note.id)
    
    def dragEnterEvent(self, event):
        """Accept drag events with files"""
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
    
    def dropEvent(self, event):
        """Handle dropped files and images"""
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                file_path = url.toLocalFile()
                # Check if file is an image or document
                if file_path.lower().endswith(('.pdf', '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.doc', '.docx')):
                    if file_path not in self.note.attachments:
                        self.note.attachments.append(file_path)
                        self.main_window.save_notes()
                        try:
                            winsound.Beep(1000, 100)
                        except:
                            pass
            self.update()
    
    def mouseDoubleClickEvent(self, event):
        if self.note.minimized:
            self.note.minimized = False
            self.setGeometry(self.note.x, self.note.y, 300, 350)
            self.minimize_signal.emit(self.note.id, False)
        else:
            # Only edit if double-clicking on content area (avoid menu and pin)
            if not self.is_on_menu_dots(event.position().toPoint()) and \
               not self.is_on_pin(event.position().toPoint()) and \
               event.position().y() > 60:
                self.edit_signal.emit(self.note.id)
    
    def show_message_box(self, title, message, is_error=False):
        """Show a styled message box with readable text"""
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(title)
        msg_box.setText(message)
        msg_box.setStyleSheet("""
            QMessageBox {
                background-color: #ffffff;
            }
            QMessageBox QLabel {
                color: #000000;
            }
            QPushButton {
                background-color: #667eea;
                color: white;
                border: none;
                padding: 5px 15px;
                border-radius: 4px;
                min-width: 60px;
            }
            QPushButton:hover {
                background-color: #5568d3;
            }
        """)
        if is_error:
            msg_box.setIcon(QMessageBox.Icon.Critical)
        else:
            msg_box.setIcon(QMessageBox.Icon.Information)
        msg_box.exec()
    
    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #ffffff;
                border: 2px solid #e2e8f0;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: #667eea;
                color: white;
            }
        """)
        
        # New Note
        new_note = menu.addAction("📝 New Note")
        menu.addSeparator()
        
        # File operations
        load_note = menu.addAction("📂 Load Note...")
        save_note = menu.addAction("💾 Save Note...")
        export_note = menu.addAction("📤 Export...")
        menu.addSeparator()
        
        # Appearance
        color_action = menu.addAction("🎨 Color")
        opacity_menu = menu.addMenu("👁️ Opacity")
        opacity_100 = opacity_menu.addAction("100%")
        opacity_90 = opacity_menu.addAction("90%")
        opacity_80 = opacity_menu.addAction("80%")
        opacity_70 = opacity_menu.addAction("70%")
        opacity_60 = opacity_menu.addAction("60%")
        opacity_50 = opacity_menu.addAction("50%")
        opacity_40 = opacity_menu.addAction("40%")
        opacity_30 = opacity_menu.addAction("30%")
        opacity_20 = opacity_menu.addAction("20%")
        
        size_menu = menu.addMenu("📏 Size")
        size_small = size_menu.addAction("Small")
        size_medium = size_menu.addAction("Medium")
        size_large = size_menu.addAction("Large")
        
        # Text formatting
        font_menu = menu.addMenu("🔤 Font")
        font_segoe = font_menu.addAction("Segoe UI")
        font_arial = font_menu.addAction("Arial")
        font_times = font_menu.addAction("Times New Roman")
        font_courier = font_menu.addAction("Courier New")
        font_calibri = font_menu.addAction("Calibri")
        font_georgia = font_menu.addAction("Georgia")
        font_trebuchet = font_menu.addAction("Trebuchet MS")
        font_verdana = font_menu.addAction("Verdana")
        font_comic = font_menu.addAction("Comic Sans MS")
        font_impact = font_menu.addAction("Impact")
        font_consolas = font_menu.addAction("Consolas")
        font_tahoma = font_menu.addAction("Tahoma")
        font_garamond = font_menu.addAction("Garamond")
        font_century = font_menu.addAction("Century Gothic")
        font_palatino = font_menu.addAction("Palatino Linotype")
        
        text_size_menu = menu.addMenu("📝 Text Size")
        text_8 = text_size_menu.addAction("8pt")
        text_10 = text_size_menu.addAction("10pt")
        text_12 = text_size_menu.addAction("12pt")
        text_14 = text_size_menu.addAction("14pt")
        text_16 = text_size_menu.addAction("16pt")
        text_18 = text_size_menu.addAction("18pt")
        text_20 = text_size_menu.addAction("20pt")
        menu.addSeparator()
        
        # Features
        alarm = menu.addAction("🔔 Set Alarm...")
        edit_title = menu.addAction("✏️ Edit Title")
        attach_files = menu.addAction("📎 Attach Files...")
        starred = menu.addAction("⭐ Mark as Starred")
        menu.addSeparator()
        
        # Print & Share
        print_action = menu.addAction("🖨️ Print...")
        duplicate = menu.addAction("📋 Duplicate")
        menu.addSeparator()
        
        # Window options
        always_on_top = menu.addAction("📌 Always on Top")
        always_on_top.setCheckable(True)
        lock_note = menu.addAction("🔒 Lock Note")
        lock_note.setCheckable(True)
        minimize = menu.addAction("⬇️ Minimize")
        menu.addSeparator()
        
        # Note info
        locate = menu.addAction("📁 Properties...")
        menu.addSeparator()
        
        # Delete
        delete_action = menu.addAction("🗑️ Delete Note")
        
        action = menu.exec(self.mapToGlobal(event.pos()))
        
        # Handle actions
        if action == new_note:
            try:
                winsound.Beep(1000, 100)
            except:
                pass
        elif action == save_note:
            # Create notes folder if it doesn't exist
            notes_dir = os.path.expanduser("~/Documents/Sticky_Notes")
            os.makedirs(notes_dir, exist_ok=True)
            
            # Generate filename
            default_filename = f"note_{self.note.title.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            filepath = os.path.join(notes_dir, default_filename)
            
            filename, _ = QFileDialog.getSaveFileName(
                self, 
                "Save Note as JSON",
                filepath,
                "JSON Files (*.json)"
            )
            if filename:
                try:
                    # Ensure the directory exists
                    os.makedirs(os.path.dirname(filename), exist_ok=True)
                    with open(filename, 'w') as f:
                        json.dump(self.note.to_dict(), f, indent=2)
                    winsound.Beep(1000, 100)
                    self.show_message_box("Success", f"Note saved to:\n{filename}")
                except Exception as e:
                    self.show_message_box("Error", f"Error saving note: {e}", is_error=True)
        elif action == load_note:
            notes_dir = os.path.expanduser("~/Documents/Sticky_Notes")
            os.makedirs(notes_dir, exist_ok=True)
            
            filename, _ = QFileDialog.getOpenFileName(
                self,
                "Load Note from JSON",
                notes_dir,
                "JSON Files (*.json)"
            )
            if filename:
                try:
                    with open(filename, 'r') as f:
                        note_data = json.load(f)
                    # Update current note with loaded data
                    self.note.title = note_data.get('title', '')
                    self.note.pages = note_data.get('pages', [note_data.get('content', '')])
                    self.note.current_page = 0
                    self.note.color = note_data.get('color', '#FFE5B4')
                    self.note.starred = note_data.get('starred', False)
                    self.note.locked = note_data.get('locked', False)
                    self.main_window.save_notes()
                    self.update()
                    winsound.Beep(1000, 100)
                    self.show_message_box("Success", "Note loaded successfully!")
                except Exception as e:
                    self.show_message_box("Error", f"Error loading note: {e}", is_error=True)
        elif action == export_note:
            # Create notes folder if it doesn't exist
            notes_dir = os.path.expanduser("~/Documents/Sticky_Notes")
            os.makedirs(notes_dir, exist_ok=True)
            
            # Generate backup filename
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"note_{self.note.title.replace(' ', '_')}_{timestamp}.json"
            filepath = os.path.join(notes_dir, filename)
            
            try:
                with open(filepath, 'w') as f:
                    json.dump(self.note.to_dict(), f, indent=2)
                winsound.Beep(1000, 100)
                self.show_message_box("Success", f"Note exported and saved to:\n{filepath}")
            except Exception as e:
                self.show_message_box("Error", f"Error exporting note: {e}", is_error=True)
        elif action == color_action:
            # Create color dialog with native appearance for better visibility
            options = QColorDialog.ColorDialogOption.ShowAlphaChannel
            color = QColorDialog.getColor(QColor(self.note.color), None, "Choose Note Color", options)
            if color.isValid():
                self.note.color = color.name()
                self.setStyleSheet(f"QWidget {{ background-color: {self.note.color}; }}")
                self.main_window.save_notes()
        elif action == opacity_100:
            self.setWindowOpacity(1.0)
        elif action == opacity_90:
            self.setWindowOpacity(0.90)
        elif action == opacity_80:
            self.setWindowOpacity(0.80)
        elif action == opacity_70:
            self.setWindowOpacity(0.70)
        elif action == opacity_60:
            self.setWindowOpacity(0.60)
        elif action == opacity_50:
            self.setWindowOpacity(0.50)
        elif action == opacity_40:
            self.setWindowOpacity(0.40)
        elif action == opacity_30:
            self.setWindowOpacity(0.30)
        elif action == opacity_20:
            self.setWindowOpacity(0.20)
        elif action == size_small:
            self.setGeometry(self.note.x, self.note.y, 250, 300)
        elif action == size_medium:
            self.setGeometry(self.note.x, self.note.y, 300, 350)
        elif action == size_large:
            self.setGeometry(self.note.x, self.note.y, 350, 400)
        elif action == font_segoe:
            self.note.font_family = "Segoe UI"
            self.main_window.save_notes()
            self.update()
        elif action == font_arial:
            self.note.font_family = "Arial"
            self.main_window.save_notes()
            self.update()
        elif action == font_times:
            self.note.font_family = "Times New Roman"
            self.main_window.save_notes()
            self.update()
        elif action == font_courier:
            self.note.font_family = "Courier New"
            self.main_window.save_notes()
            self.update()
        elif action == font_calibri:
            self.note.font_family = "Calibri"
            self.main_window.save_notes()
            self.update()
        elif action == font_georgia:
            self.note.font_family = "Georgia"
            self.main_window.save_notes()
            self.update()
        elif action == font_trebuchet:
            self.note.font_family = "Trebuchet MS"
            self.main_window.save_notes()
            self.update()
        elif action == font_verdana:
            self.note.font_family = "Verdana"
            self.main_window.save_notes()
            self.update()
        elif action == font_comic:
            self.note.font_family = "Comic Sans MS"
            self.main_window.save_notes()
            self.update()
        elif action == font_impact:
            self.note.font_family = "Impact"
            self.main_window.save_notes()
            self.update()
        elif action == font_consolas:
            self.note.font_family = "Consolas"
            self.main_window.save_notes()
            self.update()
        elif action == font_tahoma:
            self.note.font_family = "Tahoma"
            self.main_window.save_notes()
            self.update()
        elif action == font_garamond:
            self.note.font_family = "Garamond"
            self.main_window.save_notes()
            self.update()
        elif action == font_century:
            self.note.font_family = "Century Gothic"
            self.main_window.save_notes()
            self.update()
        elif action == font_palatino:
            self.note.font_family = "Palatino Linotype"
            self.main_window.save_notes()
            self.update()
        elif action == text_8:
            self.note.font_size = 8
            self.main_window.save_notes()
            self.update()
        elif action == text_10:
            self.note.font_size = 10
            self.main_window.save_notes()
            self.update()
        elif action == text_12:
            self.note.font_size = 12
            self.main_window.save_notes()
            self.update()
        elif action == text_14:
            self.note.font_size = 14
            self.main_window.save_notes()
            self.update()
        elif action == text_16:
            self.note.font_size = 16
            self.main_window.save_notes()
            self.update()
        elif action == text_18:
            self.note.font_size = 18
            self.main_window.save_notes()
            self.update()
        elif action == text_20:
            self.note.font_size = 20
            self.main_window.save_notes()
            self.update()
        elif action == alarm:
            dialog = AlarmDialog(self.note, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                time_str = dialog.time_input.text()
                self.note.alarm_time = time_str
                self.main_window.save_notes()
                try:
                    winsound.Beep(1000, 100)
                    winsound.Beep(800, 100)
                except:
                    pass
        elif action == edit_title:
            self.edit_signal.emit(self.note.id)
        elif action == attach_files:
            # Open file browser to attach files
            files, _ = QFileDialog.getOpenFileNames(
                self,
                "Attach Files to Note",
                os.path.expanduser("~"),
                "All Files (*);;PDF (*.pdf);;Images (*.png *.jpg *.jpeg *.gif *.bmp);;Documents (*.doc *.docx)"
            )
            for file_path in files:
                if file_path not in self.note.attachments:
                    self.note.attachments.append(file_path)
            if files:
                self.main_window.save_notes()
                self.update()
                try:
                    winsound.Beep(1000, 100)
                except:
                    pass
        elif action == starred:
            self.note.starred = not self.note.starred
            self.main_window.save_notes()
            try:
                winsound.Beep(900, 100)
            except:
                pass
        elif action == print_action:
            try:
                winsound.Beep(900, 100)
            except:
                pass
        elif action == duplicate:
            new_note = StickyNote(
                str(datetime.now().timestamp()),
                self.note.title + " (copy)",
                self.note.content,
                self.note.color
            )
            self.main_window.notes[new_note.id] = new_note
            self.main_window.show_desktop_note(new_note.id)
            self.main_window.update_panel()
            self.main_window.save_notes()
            try:
                winsound.Beep(800, 80)
                winsound.Beep(900, 80)
            except:
                pass
        elif action == always_on_top:
            self.note.always_on_top = not self.note.always_on_top
            self.main_window.save_notes()
            flags = self.windowFlags()
            if self.note.always_on_top:
                self.setWindowFlags(flags | Qt.WindowType.WindowStaysOnTopHint)
            else:
                self.setWindowFlags(flags & ~Qt.WindowType.WindowStaysOnTopHint)
            self.show()
            try:
                winsound.Beep(700, 100)
            except:
                pass
        elif action == lock_note:
            self.note.locked = not self.note.locked
            self.main_window.save_notes()
            try:
                winsound.Beep(600, 100)
            except:
                pass
        elif action == locate:
            created_date = datetime.fromisoformat(self.note.created).strftime("%m/%d/%Y %I:%M %p")
            props = f"""Note Properties

Title: {self.note.title}
Created: {created_date}
Color: {self.note.color}
Position: ({self.note.x}, {self.note.y})
Size: {self.width()} x {self.height()}
Starred: {'Yes' if self.note.starred else 'No'}
Locked: {'Yes' if self.note.locked else 'No'}
Always on Top: {'Yes' if self.note.always_on_top else 'No'}
Alarm: {self.note.alarm_time or 'Not set'}"""
            # Show properties in a message box
            self.show_message_box("📁 Note Properties", props)
        elif action == minimize:
            self.play_minimize_sound()
            self.note.minimized = True
            self.setGeometry(self.note.x, self.note.y, 64, 64)
            self.minimize_signal.emit(self.note.id, True)
        elif action == delete_action:
            self.play_delete_sound()
            self.close_signal.emit(self.note.id)
    
    def play_attach_sound(self):
        try:
            winsound.Beep(800, 100)
            winsound.Beep(1000, 100)
        except:
            pass
    
    def play_minimize_sound(self):
        try:
            winsound.Beep(600, 50)
        except:
            pass
    
    def play_delete_sound(self):
        try:
            winsound.Beep(300, 100)
        except:
            pass


class AlarmDialog(QDialog):
    def __init__(self, note=None, parent=None):
        super().__init__(parent)
        self.note = note
        self.setWindowTitle("🔔 Set Alarm")
        self.setGeometry(150, 150, 350, 200)
        self.setStyleSheet("""
            QDialog {
                background: #ffffff;
            }
            QLabel {
                color: #2d3748;
                font-weight: bold;
            }
            QLineEdit {
                border: 2px solid #e2e8f0;
                border-radius: 8px;
                padding: 8px;
                font-size: 10px;
            }
            QLineEdit:focus {
                border: 2px solid #667eea;
            }
            QPushButton {
                padding: 8px 16px;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                color: white;
                border: none;
                border-radius: 6px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: linear-gradient(135deg, #5568d3 0%, #6a3f91 100%);
            }
        """)
        
        layout = QVBoxLayout()
        
        label = QLabel("Set alarm time (HH:MM):")
        layout.addWidget(label)
        
        self.time_input = QLineEdit()
        self.time_input.setPlaceholderText("14:30")
        layout.addWidget(self.time_input)
        
        button_layout = QHBoxLayout()
        set_btn = QPushButton("Set Alarm")
        cancel_btn = QPushButton("Cancel")
        set_btn.clicked.connect(self.accept)
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(set_btn)
        button_layout.addWidget(cancel_btn)
        layout.addLayout(button_layout)
        
        self.setLayout(layout)


class NoteEditorDialog(QDialog):
    def __init__(self, note=None, parent=None):
        super().__init__(parent)
        self.note = note or StickyNote(str(datetime.now().timestamp()))
        self.setWindowTitle("✏️ Edit Note")
        self.setGeometry(100, 100, 450, 400)
        self.setStyleSheet("""
            QDialog {
                background: #ffffff;
            }
            QLabel {
                color: #2d3748;
                font-weight: bold;
                font-size: 11px;
            }
            QLineEdit, QTextEdit {
                border: 2px solid #e2e8f0;
                border-radius: 8px;
                padding: 10px;
                font-family: 'Segoe Print';
                background-color: #f7fafc;
                color: #2d3748;
            }
            QLineEdit:focus, QTextEdit:focus {
                border: 2px solid #667eea;
                background-color: white;
            }
            QPushButton {
                padding: 10px 20px;
                background-color: #667eea;
                color: white;
                border: none;
                border-radius: 6px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #764ba2;
            }
        """)
        self.setup_ui()
    
    def setup_ui(self):
        layout = QVBoxLayout()
        
        layout.addWidget(QLabel("📝 Title:"))
        self.title_input = QLineEdit()
        self.title_input.setText(self.note.title)
        self.title_input.setFont(QFont('Segoe Print', 11))
        layout.addWidget(self.title_input)
        
        layout.addWidget(QLabel("📄 Content:"))
        self.content_input = QTextEdit()
        self.content_input.setText(self.note.content)
        self.content_input.setFont(QFont('Segoe Print', 10))
        layout.addWidget(self.content_input)
        
        # Page indicator if multiple pages
        if len(self.note.pages) > 1:
            page_info = QLabel(f"📖 Page {self.note.current_page + 1} of {len(self.note.pages)}")
            page_info.setStyleSheet("color: #667eea; font-weight: bold;")
            layout.addWidget(page_info)
        
        color_layout = QHBoxLayout()
        color_layout.addWidget(QLabel("🎨 Color:"))
        self.color_button = QPushButton()
        self.color_button.setFixedSize(50, 40)
        self.update_color_button()
        self.color_button.clicked.connect(self.select_color)
        color_layout.addWidget(self.color_button)
        color_layout.addStretch()
        layout.addLayout(color_layout)
        
        button_layout = QHBoxLayout()
        save_btn = QPushButton("✅ Save")
        save_btn.clicked.connect(self.save_note)
        cancel_btn = QPushButton("❌ Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(save_btn)
        button_layout.addWidget(cancel_btn)
        layout.addLayout(button_layout)
        
        self.setLayout(layout)
    
    def update_color_button(self):
        self.color_button.setStyleSheet(f"background-color: {self.note.color}; border: 3px solid #333;")
    
    def select_color(self):
        color = QColorDialog.getColor(QColor(self.note.color), self, "Choose Note Color")
        if color.isValid():
            self.note.color = color.name()
            self.update_color_button()
    
    def save_note(self):
        self.note.title = self.title_input.text()
        self.note.content = self.content_input.toPlainText()
        self.accept()


class PanelNoteWidget(QWidget):
    edit_signal = pyqtSignal(str)
    delete_signal = pyqtSignal(str)
    detach_signal = pyqtSignal(str)
    
    def __init__(self, note, parent=None):
        super().__init__(parent)
        self.note = note
        self.setFixedHeight(160)
        self.setMinimumWidth(300)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.is_hovered = False
        self.setMouseTracking(True)
    
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Draw soft shadow
        shadow_color = QColor(0, 0, 0, 15)
        painter.fillRect(4, 4, 318, 156, shadow_color)
        
        # Draw note background with gradient (like actual sticky note)
        gradient = QLinearGradient(0, 0, 320, 160)
        color = QColor(self.note.color)
        gradient.setColorAt(0, color.lighter(108))
        gradient.setColorAt(1, color)
        
        painter.setBrush(QBrush(gradient))
        painter.setPen(QPen(QColor(180, 180, 180), 1))
        painter.drawRoundedRect(2, 2, 318, 156, 12, 12)
        
        # Date at top left
        date_str = datetime.fromisoformat(self.note.created).strftime("%m/%d/%Y")
        painter.setPen(QPen(QColor(60, 60, 60)))
        painter.setFont(QFont('Arial', 9))
        painter.drawText(14, 14, 200, 16, Qt.AlignmentFlag.AlignLeft, date_str)
        
        # Edit icon at top right (black square with pencil)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(20, 20, 20)))
        painter.drawRoundedRect(298, 10, 20, 20, 3, 3)
        
        # Pencil icon
        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.drawLine(303, 22, 313, 12)
        painter.drawLine(313, 12, 315, 10)
        
        # Title with star icon if starred
        painter.setPen(QPen(QColor(20, 20, 20)))
        title_font = QFont('Segoe UI', 13, QFont.Weight.Bold)
        painter.setFont(title_font)
        
        # Build title text with star if starred
        display_title = ("★ " if self.note.starred else "") + (self.note.title or "Untitled")
        
        # Draw title with or without star
        painter.drawText(14, 32, 285, 22, Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextSingleLine, 
                        display_title)
        
        # Horizontal separator line
        painter.setPen(QPen(QColor(150, 150, 150), 1))
        painter.drawLine(14, 58, 306, 58)
        
        # Content preview
        content_font = QFont('Segoe UI', 9)
        painter.setFont(content_font)
        painter.setPen(QPen(QColor(60, 60, 60)))
        preview_text = self.note.content[:70] + "..." if len(self.note.content) > 70 else self.note.content
        painter.drawText(14, 68, 292, 80, Qt.TextFlag.TextWordWrap, preview_text)
        
        # Time at bottom
        time_str = datetime.fromisoformat(self.note.created).strftime("%I:%M%p, %A").lower()
        painter.setPen(QPen(QColor(100, 100, 100)))
        painter.setFont(QFont('Arial', 8))
        painter.drawText(14, 148, 292, 14, Qt.AlignmentFlag.AlignLeft, time_str)
        
        # Starred indicator (small star at bottom right)
        if self.note.starred:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(255, 200, 0)))
            star_points = QPolygonF([
                QPointF(305, 145), QPointF(308, 152), QPointF(315, 152), 
                QPointF(310, 156), QPointF(312, 162), QPointF(305, 158)
            ])
            painter.drawPolygon(star_points)
        
        # Locked indicator (small lock at bottom right if locked)
        if self.note.locked:
            painter.setPen(QPen(QColor(200, 50, 50), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(302, 150, 10, 8)
            painter.drawArc(304, 148, 6, 4, 0, 180 * 16)
        
        # Hover effect - subtle border
        if self.is_hovered:
            painter.setPen(QPen(QColor(102, 126, 234), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(2, 2, 318, 156, 12, 12)
    
    def enterEvent(self, event):
        self.is_hovered = True
        self.update()
    
    def leaveEvent(self, event):
        self.is_hovered = False
        self.update()
    
    def mousePressEvent(self, event):
        self.detach_signal.emit(self.note.id)
    
    def mouseDoubleClickEvent(self, event):
        self.edit_signal.emit(self.note.id)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("📌 Pitch Notes")
        self.setGeometry(100, 100, 395, 780)
        
        # Prevent maximize - lock to fixed size
        self.setFixedSize(400, 780)
        
        # Set window icon - handle both development and bundled environments
        self._set_window_icon()
        
        self.setStyleSheet("""
            QMainWindow {
                background: #ffffff;
            }
        """)
        
        self.notes = {}
        self.panel_widgets = {}
        self.desktop_widgets = {}
        self.data_file = Path.home() / '.pitchiluxe' / 'notes.json'
        self.data_file.parent.mkdir(exist_ok=True)
        
        self.setup_ui()
        self.load_notes()
    
    def _set_window_icon(self):
        """Set window icon, handling both development and bundled environments"""
        try:
            # Try different possible locations for the icon file
            icon_paths = [
                Path(__file__).parent / 'icon.ico',  # Development
                Path(sys.executable).parent / 'icon.ico',  # Bundled (same dir as exe)
                Path(sys.executable).parent / '_internal' / 'icon.ico',  # PyInstaller internal
            ]
            
            # If running as PyInstaller bundle, check the _internal directory
            if getattr(sys, 'frozen', False):
                base_dir = Path(sys.executable).parent
                icon_paths = [
                    base_dir / 'icon.ico',
                    base_dir / '_internal' / 'icon.ico',
                ]
            
            for icon_path in icon_paths:
                if icon_path.exists():
                    self.setWindowIcon(QIcon(str(icon_path)))
                    return
            
            # If no icon found, try to create one programmatically
            self._create_fallback_icon()
        except Exception as e:
            print(f"Error setting window icon: {e}")
    
    def _create_fallback_icon(self):
        """Create a fallback icon if file not found"""
        try:
            pixmap = QPixmap(256, 256)
            pixmap.fill(QColor(255, 229, 51, 0))  # Transparent background
            painter = QPainter(pixmap)
            
            # Draw yellow sticky note
            painter.setBrush(QColor(255, 229, 51))
            painter.setPen(QPen(QColor(200, 180, 20), 2))
            painter.drawRect(20, 20, 216, 216)
            
            # Draw red pin
            painter.setBrush(QColor(220, 50, 50))
            painter.setPen(QPen(QColor(150, 30, 30), 2))
            painter.drawEllipse(100, 30, 56, 56)
            
            painter.end()
            self.setWindowIcon(QIcon(pixmap))
        except Exception:
            pass
    
    def setup_ui(self):
        central_widget = QWidget()
        central_widget.setStyleSheet("""
            QWidget {
                background: #16202b;
            }
        """)
        self.setCentralWidget(central_widget)
        
        main_layout = QHBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # ===== MAIN PANEL (FULL WIDTH) =====
        self.panel_widget = QWidget()
        self.panel_widget.setStyleSheet("""
            QWidget {
                background: #16202b;
            }
        """)
        
        panel_layout = QVBoxLayout()
        panel_layout.setContentsMargins(16, 16, 16, 16)
        panel_layout.setSpacing(16)
        
        # Header with icon and title
        header_widget = QWidget()
        header_widget.setStyleSheet("""
            QWidget {
                background: #2d3748;
                border-radius: 16px;
            }
        """)
        header_layout = QVBoxLayout()
        header_layout.setContentsMargins(16, 16, 16, 16)
        header_layout.setSpacing(8)
        
        # Header content - icons on sides, title in middle
        header_content = QHBoxLayout()
        header_content.setSpacing(12)
        
        # Left pin icon
        header_icon = QLabel("📌")
        header_icon.setFont(QFont('Arial', 28))
        header_content.addWidget(header_icon)
        
        # Title in the middle
        header_title = QLabel("Pitch Notes")
        header_title.setFont(QFont('Segoe UI', 22, QFont.Weight.Bold))
        header_title.setStyleSheet("color: #ffffff; letter-spacing: 1px;")
        header_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_content.addWidget(header_title, 1)
        
        # Right sticky note icon
        sticky_note_icon = QLabel("📝")
        sticky_note_icon.setFont(QFont('Arial', 26))
        header_content.addWidget(sticky_note_icon)
        
        header_layout.addLayout(header_content)
        
        # Subtitle
        subtitle = QLabel("Organize Your Ideas")
        subtitle.setFont(QFont('Segoe UI', 10))
        subtitle.setStyleSheet("color: rgba(255, 255, 255, 0.8); font-style: italic; letter-spacing: 0.5px;")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(subtitle)
        
        header_widget.setLayout(header_layout)
        panel_layout.addWidget(header_widget)
        
        # New Note button
        new_note_btn = QPushButton("✨ Create New Note")
        new_note_btn.setFont(QFont('Segoe UI', 12, QFont.Weight.Bold))
        new_note_btn.setStyleSheet("""
            QPushButton {
                padding: 18px;
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                color: white;
                border: none;
                border-radius: 14px;
                font-weight: bold;
                letter-spacing: 1px;
            }
            QPushButton:hover {
                background: linear-gradient(135deg, #5568d3 0%, #6a3f91 100%);
                padding: 19px;
            }
            QPushButton:pressed {
                background: linear-gradient(135deg, #4450d1 0%, #5a2f81 100%);
            }
        """)
        new_note_btn.setMinimumHeight(56)
        new_note_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_note_btn.clicked.connect(self.create_new_note)
        panel_layout.addWidget(new_note_btn)
        
        # Search
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 Search your notes...")
        self.search_input.setFont(QFont('Segoe UI', 10))
        self.search_input.setStyleSheet("""
            QLineEdit {
                padding: 14px 16px;
                border: 2px solid #2d3e52;
                border-radius: 12px;
                background-color: #1f2a38;
                color: #ffffff;
                selection-background-color: #667eea;
            }
            QLineEdit:focus {
                border: 2px solid #667eea;
                background-color: #1f2a38;
            }
        """)
        self.search_input.setMinimumHeight(44)
        self.search_input.textChanged.connect(self.filter_notes)
        panel_layout.addWidget(self.search_input)
        
        # Notes label
        notes_label = QLabel("📚 Your Archive")
        notes_label.setFont(QFont('Segoe UI', 12, QFont.Weight.Bold))
        notes_label.setStyleSheet("color: #a0aec0; margin-top: 10px;")
        panel_layout.addWidget(notes_label)
        
        # Notes list with scroll
        scroll = QScrollArea()
        scroll.setStyleSheet("""
            QScrollArea {
                border: none;
                border-radius: 12px;
                background-color: #16202b;
            }
            QScrollBar:vertical {
                border: none;
                background: transparent;
                width: 0px;
                margin: 0px 0px 0px 0px;
            }
            QScrollBar::handle:vertical {
                background: transparent;
                border-radius: 0px;
                min-height: 0px;
            }
            QScrollBar::handle:vertical:hover {
                background: transparent;
            }
            QScrollBar::add-line:vertical {
                width: 0px;
                height: 0px;
            }
            QScrollBar::sub-line:vertical {
                width: 0px;
                height: 0px;
            }
        """)
        scroll.setWidgetResizable(True)
        
        self.panel_notes_list = QListWidget()
        self.panel_notes_list.setFont(QFont('Segoe UI', 10))
        self.panel_notes_list.setStyleSheet("""
            QListWidget {
                border: none;
                background-color: #16202b;
            }
            QListWidget::item {
                padding: 8px;
                margin: 8px;
                background-color: #16202b;
            }
        """)
        scroll.setWidget(self.panel_notes_list)
        panel_layout.addWidget(scroll)
        
        # Empty state message
        self.empty_message = QLabel(
            "✨ No notes yet!\n\n"
            "👇 Click the button above\n"
            "to create your first note\n\n"
            "🚀 Get started now!"
        )
        self.empty_message.setFont(QFont('Segoe UI', 11))
        self.empty_message.setStyleSheet("""
            QLabel {
                color: #4a5f7f;
                text-align: center;
                padding: 40px 20px;
                font-style: italic;
            }
        """)
        self.empty_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # Footer with note count
        footer_widget = QWidget()
        footer_widget.setStyleSheet("""
            QWidget {
                background: transparent;
                border-radius: 10px;
            }
        """)
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(16, 12, 16, 12)
        self.note_count = QLabel("📌 0 notes")
        self.note_count.setFont(QFont('Segoe UI', 11, QFont.Weight.Bold))
        self.note_count.setStyleSheet("color: #667eea;")
        footer_layout.addWidget(self.note_count)
        footer_layout.addStretch()
        footer_widget.setLayout(footer_layout)
        footer_widget.setMaximumWidth(800)
        panel_layout.addWidget(footer_widget)
        
        self.panel_widget.setLayout(panel_layout)
        self.panel_widget.setMaximumWidth(800)
        
        # Create a wrapper layout to center the panel and footer
        wrapper_layout = QVBoxLayout()
        wrapper_layout.setContentsMargins(0, 0, 0, 0)
        wrapper_layout.setSpacing(16)
        
        # Center the panel horizontally
        panel_h_layout = QHBoxLayout()
        panel_h_layout.setContentsMargins(0, 0, 0, 0)
        panel_h_layout.addStretch()
        panel_h_layout.addWidget(self.panel_widget)
        panel_h_layout.addStretch()
        wrapper_layout.addLayout(panel_h_layout, 1)
        
        # Center the footer horizontally
        footer_h_layout = QHBoxLayout()
        footer_h_layout.setContentsMargins(0, 0, 0, 0)
        footer_h_layout.addStretch()
        footer_h_layout.addWidget(footer_widget)
        footer_h_layout.addStretch()
        wrapper_layout.addLayout(footer_h_layout, 0)
        
        main_layout.addLayout(wrapper_layout, 1)
        
        central_widget.setLayout(main_layout)
    
    def create_new_note(self):
        note_id = str(datetime.now().timestamp())
        note = StickyNote(note_id, attached=True)
        
        dialog = NoteEditorDialog(note, self)
        if dialog.exec() == dialog.DialogCode.Accepted:
            self.notes[note_id] = note
            self.update_panel()
            self.save_notes()
            try:
                winsound.Beep(1000, 100)
            except:
                pass
    
    def update_panel(self):
        self.panel_notes_list.clear()
        self.panel_widgets.clear()
        
        attached_notes = [n for n in self.notes.values() if n.attached]
        
        # Show empty message if no notes
        if len(attached_notes) == 0:
            empty_message = QLabel(
                "✨ No notes yet!\n\n"
                "👇 Click the button above\n"
                "to create your first note\n\n"
                "🚀 Get started now!"
            )
            empty_message.setFont(QFont('Segoe UI', 11))
            empty_message.setStyleSheet("""
                QLabel {
                    color: #a0aec0;
                    text-align: center;
                    padding: 40px 20px;
                    font-style: italic;
                }
            """)
            empty_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
            item = QListWidgetItem(self.panel_notes_list)
            item.setSizeHint(empty_message.sizeHint())
            self.panel_notes_list.addItem(item)
            self.panel_notes_list.setItemWidget(item, empty_message)
        else:
            for note_id, note in self.notes.items():
                if note.attached:
                    widget = PanelNoteWidget(note)
                    widget.edit_signal.connect(self.edit_note)
                    widget.delete_signal.connect(self.delete_note)
                    widget.detach_signal.connect(self.detach_note)
                    
                    item = QListWidgetItem(self.panel_notes_list)
                    item.setSizeHint(widget.sizeHint())
                    self.panel_notes_list.addItem(item)
                    self.panel_notes_list.setItemWidget(item, widget)
                    self.panel_widgets[note_id] = widget
        
        self.note_count.setText(f"📌 {len(attached_notes)} notes")
    
    def detach_note(self, note_id):
        if note_id in self.notes:
            note = self.notes[note_id]
            note.attached = False
            self.update_panel()
            self.show_desktop_note(note_id)
            self.save_notes()
            try:
                winsound.Beep(800, 100)
                winsound.Beep(900, 100)
            except:
                pass
    
    def show_desktop_note(self, note_id):
        if note_id in self.notes and note_id not in self.desktop_widgets:
            note = self.notes[note_id]
            widget = DesktopNote(note, self)
            widget.edit_signal.connect(self.edit_note)
            widget.close_signal.connect(self.delete_note)
            widget.attached_signal.connect(self.reattach_note)
            widget.minimize_signal.connect(self.on_minimize)
            widget.position_changed.connect(lambda: self.save_notes())
            
            # Apply always on top flag if set
            if note.always_on_top:
                widget.setWindowFlags(widget.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
            
            widget.show()
            self.desktop_widgets[note_id] = widget
    
    def reattach_note(self, note_id):
        if note_id in self.notes:
            note = self.notes[note_id]
            note.attached = True
            if note_id in self.desktop_widgets:
                self.desktop_widgets[note_id].close()
                del self.desktop_widgets[note_id]
            self.update_panel()
            self.save_notes()
            try:
                winsound.Beep(1000, 80)
                winsound.Beep(1200, 80)
            except:
                pass
    
    def edit_note(self, note_id):
        if note_id in self.notes:
            note = self.notes[note_id]
            dialog = NoteEditorDialog(note, self)
            if dialog.exec() == dialog.DialogCode.Accepted:
                self.notes[note_id] = note
                self.update_panel()
                if note_id in self.desktop_widgets:
                    self.desktop_widgets[note_id].update()
                self.save_notes()
    
    def delete_note(self, note_id):
        if note_id in self.notes:
            del self.notes[note_id]
            if note_id in self.desktop_widgets:
                self.desktop_widgets[note_id].close()
                del self.desktop_widgets[note_id]
            self.update_panel()
            self.save_notes()
    
    def on_minimize(self, note_id, minimized):
        if note_id in self.desktop_widgets:
            self.save_notes()
    
    def filter_notes(self):
        search_text = self.search_input.text().lower()
        for i in range(self.panel_notes_list.count()):
            item = self.panel_notes_list.item(i)
            widget = self.panel_notes_list.itemWidget(item)
            if widget:
                visible = search_text in widget.note.title.lower() or search_text in widget.note.content.lower()
                item.setHidden(not visible)
    
    def save_notes(self):
        data = {note_id: note.to_dict() for note_id, note in self.notes.items()}
        with open(self.data_file, 'w') as f:
            json.dump(data, f, indent=2)
    
    def load_notes(self):
        if self.data_file.exists():
            try:
                with open(self.data_file, 'r') as f:
                    data = json.load(f)
                    for note_id, note_data in data.items():
                        note = StickyNote.from_dict(note_data)
                        self.notes[note_id] = note
            except:
                pass
        
        self.update_panel()
        
        for note_id, note in self.notes.items():
            if not note.attached:
                self.show_desktop_note(note_id)
    
    def closeEvent(self, event):
        for widget in self.desktop_widgets.values():
            widget.close()
        self.save_notes()
        event.accept()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
